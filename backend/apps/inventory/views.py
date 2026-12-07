"""Inventory views: suppliers, purchase orders, stock adjustment, and ledger history."""
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.models import Part
from apps.core.permissions import IsShopkeeper, IsShopkeeperOrStaff
from apps.inventory.models import PurchaseOrder, StockMovement, Supplier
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
