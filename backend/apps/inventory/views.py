"""Inventory views: suppliers, purchase orders, stock adjustment, and ledger history."""
from django.db.models import F, Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.models import LocationHistory, Part, PartAvailability, UpcomingStockStatus
from apps.catalog.serializers import (
    LocationHistorySerializer,
    PartDetailSerializer,
    PartListSerializer,
)
from apps.catalog.services import move_part_location, record_audit_log
from apps.core.permissions import IsShopkeeper, IsShopkeeperOrStaff
from apps.inventory.models import PurchaseOrder, StockMovement, StockMovementReason, Supplier
from apps.inventory.serializers import (
    PurchaseOrderCreateSerializer,
    PurchaseOrderReadSerializer,
    StockAdjustSerializer,
    StockMovementSerializer,
    SupplierSerializer,
)
from apps.inventory.services import (
    adjust_part_stock,
    create_purchase_order,
    receive_purchase_order,
)
from apps.orders.serializers import OrderSerializer, POSBillSerializer
from apps.orders.services import create_pos_bill


class SupplierViewSet(viewsets.ModelViewSet):
    queryset = Supplier.objects.all()
    serializer_class = SupplierSerializer
    permission_classes = [IsShopkeeper]
    search_fields = ["name", "contact_person", "phone", "gstin"]


class PurchaseOrderViewSet(viewsets.ModelViewSet):
    permission_classes = [IsShopkeeper]
    queryset = PurchaseOrder.objects.select_related("supplier").prefetch_related("items__part")
    filterset_fields = ["status", "supplier"]
    search_fields = ["po_number", "supplier__name"]

    def get_serializer_class(self):
        if self.action == "create":
            return PurchaseOrderCreateSerializer
        return PurchaseOrderReadSerializer

    def create(self, request, *args, **kwargs) -> Response:
        serializer = PurchaseOrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        po = create_purchase_order(
            supplier=serializer.validated_data["supplier"],
            items_data=serializer.validated_data["items"],
            notes=serializer.validated_data.get("notes", ""),
            actor=request.user,
        )
        return Response(PurchaseOrderReadSerializer(po).data, status=status.HTTP_201_CREATED)

    @extend_schema(summary="Receive a purchase order into inventory")
    @action(detail=True, methods=["post"], url_path="receive")
    def receive(self, request, pk=None) -> Response:
        po = self.get_object()
        updated = receive_purchase_order(po=po, actor=request.user)
        return Response(PurchaseOrderReadSerializer(updated).data)


class PartStockAdjustView(APIView):
    permission_classes = [IsShopkeeper]

    @extend_schema(request=StockAdjustSerializer, responses={200: StockMovementSerializer})
    def post(self, request, pk: int) -> Response:
        part = get_object_or_404(Part, pk=pk)
        serializer = StockAdjustSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated_part, movement = adjust_part_stock(
            part_id=part.id,
            qty_change=serializer.validated_data["qty_change"],
            reason=serializer.validated_data["reason"],
            reference_id=f"ADJ-{part.sku}",
            note=serializer.validated_data.get("note", ""),
            actor=request.user,
        )
        return Response(
            {
                "part_id": updated_part.id,
                "stock": updated_part.stock,
                "is_low_stock": updated_part.is_low_stock,
                "movement": StockMovementSerializer(movement).data,
            }
        )


class PartStockHistoryView(APIView):
    permission_classes = [IsShopkeeperOrStaff]

    @extend_schema(responses={200: StockMovementSerializer(many=True)})
    def get(self, request, pk: int) -> Response:
        part = get_object_or_404(Part, pk=pk)
        movements = StockMovement.objects.select_related("part", "actor").filter(part=part)[:100]
        return Response(StockMovementSerializer(movements, many=True).data)


class StockMovementViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsShopkeeperOrStaff]
    serializer_class = StockMovementSerializer
    queryset = StockMovement.objects.select_related("part", "actor")
    filterset_fields = ["part", "reason"]
    search_fields = ["part__name", "part__sku", "reference_id"]


class StaffPartsView(APIView):
    """Shopkeeper/Staff fast part finder with Shelf/Rack/Bin location badges."""

    permission_classes = [IsShopkeeperOrStaff]

    def get(self, request) -> Response:
        q = (request.query_params.get("q") or "").strip()
        stock_filter = (request.query_params.get("stock_filter") or "").strip().lower()
        brand_id = request.query_params.get("brand")
        model_id = request.query_params.get("model")
        category_id = request.query_params.get("category")

        qs = (
            Part.objects.select_related("category")
            .prefetch_related(
                "images",
                "variants",
                "upcoming_stocks",
                "compatible_models__brand",
                "compatible_variants__model__brand",
            )
            .filter(is_active=True)
        )
        if q:
            qs = qs.filter(
                Q(name__icontains=q)
                | Q(sku__icontains=q)
                | Q(part_number__icontains=q)
                | Q(oem_number__icontains=q)
                | Q(barcode__icontains=q)
                | Q(brand_name__icontains=q)
                | Q(shelf_no__icontains=q)
                | Q(rack_no__icontains=q)
                | Q(bin_no__icontains=q)
                | Q(compatible_models__name__icontains=q)
                | Q(compatible_models__brand__name__icontains=q)
                | Q(compatible_variants__model__name__icontains=q)
                | Q(compatible_variants__model__brand__name__icontains=q)
            )
        if brand_id and str(brand_id).isdigit():
            qs = qs.filter(
                Q(compatible_models__brand_id=int(brand_id))
                | Q(compatible_variants__model__brand_id=int(brand_id))
            )
        if model_id and str(model_id).isdigit():
            qs = qs.filter(
                Q(compatible_models__id=int(model_id))
                | Q(compatible_variants__model_id=int(model_id))
            )
        if category_id and str(category_id).isdigit():
            cid = int(category_id)
            qs = qs.filter(Q(category_id=cid) | Q(category__parent_id=cid))

        if stock_filter == "in_stock":
            qs = qs.filter(stock__gt=0)
        elif stock_filter == "low_stock":
            qs = qs.filter(stock__gt=0, stock__lte=F("low_stock_threshold"))
        elif stock_filter == "out_of_stock":
            qs = qs.filter(stock=0)
        elif stock_filter == "upcoming":
            qs = qs.filter(upcoming_stocks__status=UpcomingStockStatus.PENDING)

        qs = qs.distinct().order_by("shelf_no", "rack_no", "name")[:80]
        return Response(PartListSerializer(qs, many=True, context={"request": request}).data)


class StaffBarcodeLookupView(APIView):
    permission_classes = [IsShopkeeperOrStaff]

    def get(self, request, code: str) -> Response:
        cleaned = (code or "").strip()
        qs = Part.objects.select_related("category").prefetch_related(
            "images",
            "variants",
            "upcoming_stocks",
            "compatibilities__variant__model__brand__vehicle_type",
        )
        part = (
            qs.filter(barcode__iexact=cleaned).first()
            or qs.filter(sku__iexact=cleaned).first()
            or qs.filter(part_number__iexact=cleaned).first()
            or qs.filter(oem_number__iexact=cleaned).first()
        )
        if part is None:
            return Response(
                {"detail": f"No part found matching '{cleaned}'."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(PartDetailSerializer(part, context={"request": request}).data)


class StaffStockAdjustView(APIView):
    """Staff (+/-) stock adjust or Mark Out of Stock (no price/delete access)."""

    permission_classes = [IsShopkeeperOrStaff]

    def post(self, request) -> Response:
        part_id = request.data.get("part_id")
        part = get_object_or_404(Part, pk=part_id)
        if str(request.data.get("mark_out_of_stock", "")).lower() in ("1", "true"):
            if part.stock > 0:
                adjust_part_stock(
                    part_id=part.id,
                    qty_change=-part.stock,
                    reason=StockMovementReason.ADJUSTMENT,
                    reference_id=f"STAFF-OOS-{part.sku}",
                    note=str(request.data.get("note", "Marked out of stock by counter staff")),
                    actor=request.user,
                )
            part.availability = PartAvailability.OUT_OF_STOCK
            part.save(update_fields=["availability", "updated_at"])
            part.refresh_from_db()
            return Response(PartListSerializer(part, context={"request": request}).data)

        if "target_stock" in request.data and request.data.get("target_stock") is not None:
            target = max(0, int(request.data["target_stock"]))
            qty_change = target - part.stock
            if qty_change != 0:
                updated_part, _ = adjust_part_stock(
                    part_id=part.id,
                    qty_change=qty_change,
                    reason=str(request.data.get("reason") or StockMovementReason.STOCKTAKE),
                    reference_id=f"STAFF-SET-{part.sku}",
                    note=str(request.data.get("note", "Stock set by counter staff")),
                    actor=request.user,
                )
            else:
                updated_part = part
        else:
            serializer = StockAdjustSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            updated_part, _ = adjust_part_stock(
                part_id=part.id,
                qty_change=serializer.validated_data["qty_change"],
                reason=serializer.validated_data["reason"],
                reference_id=f"STAFF-ADJ-{part.sku}",
                note=serializer.validated_data.get("note", "Staff shelf count adjustment"),
                actor=request.user,
            )
        updated_part.availability = (
            PartAvailability.IN_STOCK if updated_part.stock > 0 else PartAvailability.OUT_OF_STOCK
        )
        updated_part.save(update_fields=["availability", "updated_at"])
        record_audit_log(
            actor=request.user,
            action="shop.stock_adjust",
            entity="Part",
            entity_id=updated_part.id,
            after={"stock": updated_part.stock, "availability": updated_part.availability},
        )
        return Response(PartListSerializer(updated_part, context={"request": request}).data)


class ShopProductDetailView(APIView):
    permission_classes = [IsShopkeeperOrStaff]

    def get(self, request, pk: int) -> Response:
        part = get_object_or_404(
            Part.objects.select_related("category", "category__parent", "supplier").prefetch_related(
                "images",
                "variants",
                "upcoming_stocks",
                "compatible_models__brand",
                "compatibilities__variant__model__brand__vehicle_type",
            ),
            pk=pk,
        )
        return Response(PartDetailSerializer(part, context={"request": request}).data)


class ShopAvailabilityView(APIView):
    """Allow staff or admin to toggle part availability (in_stock / out_of_stock)."""

    permission_classes = [IsShopkeeperOrStaff]

    def patch(self, request, pk: int) -> Response:
        part = get_object_or_404(Part, pk=pk)
        avail = str(request.data.get("availability", "")).strip()
        if avail not in (PartAvailability.IN_STOCK, PartAvailability.OUT_OF_STOCK):
            return Response(
                {"availability": "Staff can set 'in_stock' or 'out_of_stock'."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        before = part.availability
        part.availability = avail
        part.save(update_fields=["availability", "updated_at"])
        record_audit_log(
            actor=request.user,
            action="shop.availability",
            entity="Part",
            entity_id=part.id,
            before={"availability": before},
            after={"availability": avail},
        )
        return Response(PartDetailSerializer(part, context={"request": request}).data)


class ShopMoveLocationView(APIView):
    """Update Shelf/Rack/Bin for a spare part and append LocationHistory."""

    permission_classes = [IsShopkeeperOrStaff]

    def patch(self, request, pk: int) -> Response:
        part = get_object_or_404(Part, pk=pk)
        shelf_no = str(request.data.get("shelf_no", part.shelf_no)).strip()
        rack_no = str(request.data.get("rack_no", part.rack_no)).strip()
        bin_no = str(request.data.get("bin_no", part.bin_no)).strip()
        note = str(request.data.get("note", "")).strip()
        updated = move_part_location(
            part=part,
            shelf_no=shelf_no,
            rack_no=rack_no,
            bin_no=bin_no,
            note=note,
            actor=request.user,
        )
        return Response(PartDetailSerializer(updated, context={"request": request}).data)


class ShopLocationLookupView(APIView):
    """Lookup all parts assigned to a Shelf and/or Rack (stocktake friendly)."""

    permission_classes = [IsShopkeeperOrStaff]

    def get(self, request, shelf: str = "", rack: str = "") -> Response:
        shelf_q = (shelf or request.query_params.get("shelf") or "").strip()
        rack_q = (rack or request.query_params.get("rack") or "").strip()
        qs = (
            Part.objects.select_related("category")
            .prefetch_related(
                "images",
                "variants",
                "upcoming_stocks",
                "compatible_models__brand",
                "compatible_variants__model__brand",
            )
            .filter(is_active=True)
        )
        if shelf_q:
            qs = qs.filter(shelf_no__iexact=shelf_q) if "-" in shelf_q else qs.filter(shelf_no__icontains=shelf_q)
        if rack_q:
            qs = qs.filter(rack_no__iexact=rack_q) if "-" in rack_q else qs.filter(rack_no__icontains=rack_q)
        qs = qs.order_by("shelf_no", "rack_no", "bin_no", "name")[:120]
        return Response(PartListSerializer(qs, many=True, context={"request": request}).data)


class ShopStocktakeCountView(APIView):
    """Physical audit 'Mark Counted' endpoint recording stocktake verification."""

    permission_classes = [IsShopkeeperOrStaff]

    def post(self, request, pk: int) -> Response:
        part = get_object_or_404(Part, pk=pk)
        counted = int(request.data.get("counted_qty", part.stock))
        diff = counted - part.stock
        updated_part, movement = adjust_part_stock(
            part_id=part.id,
            qty_change=diff,
            reason=StockMovementReason.STOCKTAKE,
            reference_id=f"COUNT-{part.sku}",
            note=str(request.data.get("note", f"Physical audit verified at {part.shelf_no}/{part.rack_no}")),
            actor=request.user,
        )
        return Response(
            {
                "part": PartListSerializer(updated_part, context={"request": request}).data,
                "movement": StockMovementSerializer(movement).data,
            }
        )


class ShopLocationHistoryView(APIView):
    permission_classes = [IsShopkeeperOrStaff]

    def get(self, request, pk: int) -> Response:
        part = get_object_or_404(Part, pk=pk)
        rows = LocationHistory.objects.select_related("part", "changed_by").filter(part=part)[:50]
        return Response(LocationHistorySerializer(rows, many=True).data)


class StaffCounterBillView(APIView):
    permission_classes = [IsShopkeeperOrStaff]

    def post(self, request) -> Response:
        serializer = POSBillSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = create_pos_bill(
            staff_user=request.user,
            items=serializer.validated_data["items"],
            customer_phone=serializer.validated_data.get("customer_phone", ""),
            customer_name=serializer.validated_data.get("customer_name", "Walk-in Customer"),
            discount_amount=serializer.validated_data["discount_amount"],
            payment_method=serializer.validated_data["payment_method"],
            idempotency_key=serializer.validated_data.get("idempotency_key", ""),
            notes=serializer.validated_data.get("notes", ""),
        )
        return Response(OrderSerializer(order).data, status=status.HTTP_201_CREATED)
