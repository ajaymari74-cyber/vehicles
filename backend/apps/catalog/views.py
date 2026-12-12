"""Catalog API views."""
import csv
from decimal import Decimal
from io import StringIO

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.filters import PartFilter
from apps.catalog.management.commands.fetch_catalog_images import sync_all_catalog_images
from apps.catalog.models import (
    Banner,
    Brand,
    CMSPage,
    Coupon,
    NotifyMe,
    Part,
    PartAvailability,
    PartCategory,
    Review,
    ShopSettings,
    UpcomingStock,
    UpcomingStockStatus,
    VehicleModel,
    VehicleType,
    VehicleVariant,
)
from apps.catalog.serializers import (
    BannerSerializer,
    BrandSerializer,
    CMSPageSerializer,
    CouponSerializer,
    PartCategorySerializer,
    PartDetailSerializer,
    PartImageSerializer,
    PartListSerializer,
    PartWriteSerializer,
    ReviewSerializer,
    ShopSettingsSerializer,
    ShopSettingsWriteSerializer,
    UpcomingStockSerializer,
    VehicleModelSerializer,
    VehicleTypeSerializer,
    VehicleVariantSerializer,
)
from apps.catalog.services import create_or_update_part, upload_part_image
from apps.core.permissions import IsShopkeeper, IsShopkeeperOrReadOnly
from apps.inventory.models import StockMovement, StockMovementReason
from apps.notifications.models import Notification
from apps.orders.models import GarageVehicle


class VehicleTypeViewSet(viewsets.ModelViewSet):
    queryset = VehicleType.objects.all()
    serializer_class = VehicleTypeSerializer
    permission_classes = [IsShopkeeperOrReadOnly]
    pagination_class = None


class BrandViewSet(viewsets.ModelViewSet):
    queryset = Brand.objects.select_related("vehicle_type").filter(is_active=True)
    serializer_class = BrandSerializer
    permission_classes = [IsShopkeeperOrReadOnly]
    filterset_fields = ["vehicle_type"]
    search_fields = ["name"]
    pagination_class = None

    def get_queryset(self):
        user = getattr(self.request, "user", None)
        if user and user.is_authenticated and (user.role in ("shopkeeper", "staff") or user.is_superuser):
            return Brand.objects.select_related("vehicle_type").all().order_by("sort_order", "name")
        return Brand.objects.select_related("vehicle_type").filter(is_active=True).order_by("sort_order", "name")

    @extend_schema(summary="List vehicle models belonging to a brand")
    @action(detail=True, methods=["get"], permission_classes=[AllowAny], url_path="models")
    def models(self, request, pk=None) -> Response:
        brand = self.get_object()
        qs = VehicleModel.objects.select_related("brand", "brand__vehicle_type").filter(
            brand=brand,
            is_active=True,
        )
        return Response(VehicleModelSerializer(qs, many=True, context=self.get_serializer_context()).data)


class VehicleModelViewSet(viewsets.ModelViewSet):
    queryset = VehicleModel.objects.select_related("brand", "brand__vehicle_type")
    serializer_class = VehicleModelSerializer
    permission_classes = [IsShopkeeperOrReadOnly]
    filterset_fields = ["brand", "brand__vehicle_type"]
    search_fields = ["name", "brand__name"]
    pagination_class = None


class VehicleVariantViewSet(viewsets.ModelViewSet):
    queryset = VehicleVariant.objects.select_related(
        "model",
        "model__brand",
        "model__brand__vehicle_type",
    )
    serializer_class = VehicleVariantSerializer
    permission_classes = [IsShopkeeperOrReadOnly]
    filterset_fields = ["model", "fuel_type"]
    search_fields = ["name", "model__name", "model__brand__name"]
    pagination_class = None


class PartCategoryViewSet(viewsets.ModelViewSet):
    queryset = PartCategory.objects.filter(is_active=True).order_by("sort_order", "name")
    serializer_class = PartCategorySerializer
    permission_classes = [IsShopkeeperOrReadOnly]
    filterset_fields = ["parent"]
    pagination_class = None

    def get_queryset(self):
        user = getattr(self.request, "user", None)
        if user and user.is_authenticated and (user.role in ("shopkeeper", "staff") or user.is_superuser):
            return PartCategory.objects.all().order_by("sort_order", "name")
        return PartCategory.objects.filter(is_active=True).order_by("sort_order", "name")


class PartViewSet(viewsets.ModelViewSet):
    permission_classes = [IsShopkeeperOrReadOnly]
    filterset_class = PartFilter
    search_fields = [
        "name",
        "sku",
        "part_number",
        "oem_number",
        "barcode",
        "brand_name",
        "description",
        "shelf_no",
        "rack_no",
    ]
    ordering_fields = ["price", "stock", "created_at", "name"]
    ordering = ["-created_at"]

    def get_queryset(self):
        qs = (
            Part.objects.select_related("category")
            .prefetch_related(
                "images",
                "variants",
                "upcoming_stocks",
                "compatible_variants",
                "compatibilities__variant__model__brand__vehicle_type",
            )
            .all()
        )
        user = self.request.user
        if not (user.is_authenticated and user.role in ("shopkeeper", "staff")):
            qs = qs.filter(is_active=True).exclude(availability="hidden")
        return qs

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return PartWriteSerializer
        if self.action == "retrieve":
            return PartDetailSerializer
        return PartListSerializer

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        variant_param = self.request.query_params.get("variant")
        if variant_param and variant_param.isdigit():
            ctx["variant_id"] = int(variant_param)
        return ctx

    def create(self, request, *args, **kwargs) -> Response:
        serializer = PartWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        part = create_or_update_part(
            validated_data=serializer.validated_data,
            actor=request.user,
        )
        return Response(
            PartDetailSerializer(part, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs) -> Response:
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        serializer = PartWriteSerializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        part = create_or_update_part(
            validated_data=serializer.validated_data,
            actor=request.user,
            instance=instance,
        )
        return Response(
            PartDetailSerializer(part, context=self.get_serializer_context()).data
        )

    @extend_schema(summary="List parts compatible with a specific vehicle variant")
    @action(detail=False, methods=["get"], permission_classes=[AllowAny], url_path="compatible")
    def compatible(self, request) -> Response:
        variant_id = request.query_params.get("variant")
        if not variant_id or not variant_id.isdigit():
            return Response(
                {
                    "success": False,
                    "error": {
                        "code": "invalid_variant",
                        "message": "Query parameter 'variant' (integer id) is required.",
                        "details": {},
                    },
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        qs = self.filter_queryset(
            self.get_queryset().filter(compatible_variants__id=int(variant_id)).distinct()
        )
        page = self.paginate_queryset(qs)
        if page is not None:
            serializer = PartListSerializer(
                page, many=True, context={**self.get_serializer_context(), "variant_id": int(variant_id)}
            )
            return self.get_paginated_response(serializer.data)
        serializer = PartListSerializer(
            qs, many=True, context={**self.get_serializer_context(), "variant_id": int(variant_id)}
        )
        return Response(serializer.data)

    @extend_schema(summary="Lookup a part by barcode, SKU, or OEM number")
    @action(detail=False, methods=["get"], permission_classes=[AllowAny], url_path="lookup")
    def lookup(self, request) -> Response:
        code = (request.query_params.get("code") or request.query_params.get("barcode") or "").strip()
        if not code:
            return Response(
                {
                    "success": False,
                    "error": {
                        "code": "missing_code",
                        "message": "Query parameter 'code' or 'barcode' is required.",
                        "details": {},
                    },
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        part = (
            self.get_queryset()
            .filter(barcode__iexact=code)
            .first()
            or self.get_queryset().filter(sku__iexact=code).first()
            or self.get_queryset().filter(oem_number__iexact=code).first()
        )
        if part is None:
            return Response(
                {
                    "success": False,
                    "error": {
                        "code": "not_found",
                        "message": f"No part found matching '{code}'.",
                        "details": {},
                    },
                },
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(PartDetailSerializer(part, context=self.get_serializer_context()).data)

    @extend_schema(summary="Upload an image for a part (shopkeeper only)")
    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsShopkeeper],
        parser_classes=[MultiPartParser, FormParser],
        url_path="images",
    )
    def upload_image(self, request, pk=None) -> Response:
        part = self.get_object()
        is_primary = str(request.data.get("is_primary", "")).lower() in ("1", "true", "yes")
        image = upload_part_image(
            part=part,
            file_obj=request.FILES.get("image"),
            is_primary=is_primary,
        )
        return Response(
            PartImageSerializer(image, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(summary="Toggle or set part availability (in_stock, out_of_stock, hidden)")
    @action(
        detail=True,
        methods=["patch"],
        permission_classes=[IsShopkeeper],
        url_path="availability",
    )
    def set_availability(self, request, pk=None) -> Response:
        part = self.get_object()
        avail = str(request.data.get("availability", "")).strip()
        if avail not in dict(PartAvailability.choices):
            return Response(
                {"availability": "Must be one of: in_stock, out_of_stock, hidden."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        part.availability = avail
        if avail == PartAvailability.OUT_OF_STOCK and request.data.get("zero_stock"):
            part.stock = 0
        part.save(update_fields=["availability", "stock", "updated_at"])
        return Response(PartDetailSerializer(part, context=self.get_serializer_context()).data)

    @extend_schema(summary="Bulk import or preview parts from CSV (shopkeeper only)")
    @action(
        detail=False,
        methods=["post"],
        permission_classes=[IsShopkeeper],
        url_path="bulk-import",
    )
    def bulk_import(self, request) -> Response:
        raw_text = str(request.data.get("csv_text", "") or "")
        uploaded = request.FILES.get("file")
        if not raw_text and uploaded is not None:
            raw_text = uploaded.read().decode("utf-8-sig", errors="replace")
        if not raw_text.strip():
            return Response(
                {"csv_text": "Provide CSV text or a CSV file."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        preview_only = str(request.data.get("preview", "")).lower() in ("1", "true", "yes")
        reader = csv.DictReader(StringIO(raw_text.strip()))
        default_cat = PartCategory.objects.order_by("id").first()
        cat_lookup = {c.name.lower(): c for c in PartCategory.objects.all()}

        parsed_rows: list[dict] = []
        errors: list[str] = []
        for idx, row in enumerate(reader, start=2):
            sku = (row.get("sku") or "").strip()
            name = (row.get("name") or "").strip()
            if not sku or not name:
                errors.append(f"Row {idx}: sku and name are required.")
                continue
            try:
                price = Decimal(str(row.get("price") or "0").strip())
                mrp = Decimal(str(row.get("mrp") or price).strip())
                gst = Decimal(str(row.get("gst_rate") or "18").strip())
                stock = int(str(row.get("stock") or "0").strip())
                threshold = int(str(row.get("low_stock_threshold") or "5").strip())
            except Exception as exc:
                errors.append(f"Row {idx} ({sku}): invalid numeric value ({exc}).")
                continue

            cat_name = (row.get("category") or "").strip().lower()
            category = cat_lookup.get(cat_name, default_cat)
            parsed_rows.append(
                {
                    "sku": sku,
                    "part_number": (row.get("part_number") or sku).strip(),
                    "name": name,
                    "brand_name": (row.get("brand_name") or "Arul Jothi OEM").strip(),
                    "category": category,
                    "price": price,
                    "mrp": max(mrp, price),
                    "gst_rate": gst,
                    "stock": max(0, stock),
                    "low_stock_threshold": max(1, threshold),
                    "shelf_no": (row.get("shelf_no") or "").strip(),
                    "rack_no": (row.get("rack_no") or "").strip(),
                    "bin_no": (row.get("bin_no") or "").strip(),
                }
            )

        if preview_only:
            return Response(
                {
                    "preview": [
                        {
                            "sku": r["sku"],
                            "name": r["name"],
                            "brand_name": r["brand_name"],
                            "price": str(r["price"]),
                            "stock": r["stock"],
                            "shelf_no": r["shelf_no"],
                            "rack_no": r["rack_no"],
                        }
                        for r in parsed_rows
                    ],
                    "valid_count": len(parsed_rows),
                    "errors": errors,
                }
            )

        created_count = 0
        updated_count = 0
        with transaction.atomic():
            for r in parsed_rows:
                avail = PartAvailability.IN_STOCK if r["stock"] > 0 else PartAvailability.OUT_OF_STOCK
                _, created = Part.objects.update_or_create(
                    sku=r["sku"],
                    defaults={
                        "part_number": r["part_number"],
                        "name": r["name"],
                        "brand_name": r["brand_name"],
                        "category": r["category"],
                        "price": r["price"],
                        "mrp": r["mrp"],
                        "gst_rate": r["gst_rate"],
                        "stock": r["stock"],
                        "low_stock_threshold": r["low_stock_threshold"],
                        "shelf_no": r["shelf_no"],
                        "rack_no": r["rack_no"],
                        "bin_no": r["bin_no"],
                        "availability": avail,
                        "is_active": True,
                    },
                )
                if created:
                    created_count += 1
                else:
                    updated_count += 1

        return Response(
            {
                "created_count": created_count,
                "updated_count": updated_count,
                "errors": errors,
            },
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(summary="List related parts in the same category or brand")
    @action(detail=True, methods=["get"], permission_classes=[AllowAny], url_path="related")
    def related(self, request, pk=None) -> Response:
        part = self.get_object()
        parent_id = part.category.parent_id or part.category_id
        qs = (
            self.get_queryset()
            .filter(Q(category_id=part.category_id) | Q(category__parent_id=parent_id) | Q(brand_name=part.brand_name))
            .exclude(id=part.id)
            .distinct()[:8]
        )
        return Response(PartListSerializer(qs, many=True, context=self.get_serializer_context()).data)

    @extend_schema(summary="List or create customer reviews for a part")
    @action(
        detail=True,
        methods=["get", "post"],
        permission_classes=[AllowAny],
        url_path="reviews",
    )
    def reviews(self, request, pk=None) -> Response:
        part = self.get_object()
        if request.method == "GET":
            qs = part.reviews.select_related("user").all()
            return Response(ReviewSerializer(qs, many=True).data)
        if not request.user.is_authenticated:
            return Response({"detail": "Authentication credentials were not provided."}, status=status.HTTP_401_UNAUTHORIZED)
        try:
            rating = int(request.data.get("rating", 5))
        except (TypeError, ValueError):
            rating = 0
        if rating < 1 or rating > 5:
            return Response({"rating": "Rating must be between 1 and 5."}, status=status.HTTP_400_BAD_REQUEST)
        comment = str(request.data.get("comment", "")).strip()
        review, _ = Review.objects.update_or_create(
            part=part,
            user=request.user,
            defaults={"rating": rating, "comment": comment},
        )
        return Response(ReviewSerializer(review).data, status=status.HTTP_201_CREATED)


def _get_shop_settings() -> ShopSettings:
    shop = ShopSettings.objects.first()
    if shop is None:
        shop = ShopSettings.objects.create()
    return shop


class HomeFeedView(APIView):
    """Aggregated Arul Jothi mobile home feed matching customer's saved bike."""

    permission_classes = [AllowAny]

    def get(self, request) -> Response:
        ctx = {"request": request}
        variant_id = None
        my_bike = None
        variant_param = request.query_params.get("variant")
        if variant_param and variant_param.isdigit():
            variant_id = int(variant_param)
        elif request.user.is_authenticated:
            gv = (
                GarageVehicle.objects.filter(user=request.user)
                .select_related("variant", "variant__model", "variant__model__brand", "variant__model__brand__vehicle_type")
                .first()
            )
            if gv is not None:
                variant_id = gv.variant_id
                my_bike = {
                    "id": gv.id,
                    "variant_id": gv.variant_id,
                    "model_id": gv.variant.model_id,
                    "brand_id": gv.variant.model.brand_id,
                    "label": gv.variant.model.name,
                    "brand_name": gv.variant.model.brand.name,
                    "image_url": ctx["request"].build_absolute_uri(gv.variant.model.resolved_image_url)
                    if gv.variant.model.resolved_image_url.startswith("/")
                    else gv.variant.model.resolved_image_url,
                }
        if variant_id:
            ctx["variant_id"] = variant_id

        banners = Banner.objects.filter(is_active=True).order_by("sort_order", "id")
        brands = Brand.objects.select_related("vehicle_type").filter(is_active=True).order_by("sort_order", "name")
        categories = PartCategory.objects.filter(parent__isnull=True, is_active=True).order_by("sort_order", "name")

        base_parts = (
            Part.objects.select_related("category")
            .prefetch_related("images", "variants", "upcoming_stocks", "compatible_variants")
            .filter(is_active=True)
            .exclude(availability="hidden")
        )
        popular_parts = base_parts.filter(is_featured=True).order_by("-id")[:10]
        if variant_id:
            recommended_qs = base_parts.filter(compatible_variants__id=variant_id).distinct()[:10]
        else:
            recommended_qs = base_parts.filter(stock__gt=0).order_by("-created_at")[:10]

        notified_ids: set[int] = set()
        if request.user.is_authenticated:
            notified_ids = set(
                NotifyMe.objects.filter(user=request.user).values_list("part_id", flat=True)
            )
        upcoming = (
            UpcomingStock.objects.select_related("part")
            .prefetch_related("part__images")
            .filter(status=UpcomingStockStatus.PENDING)
            .order_by("expected_date")[:10]
        )

        return Response(
            {
                "my_bike": my_bike,
                "shop_info": ShopSettingsSerializer(_get_shop_settings(), context=ctx).data,
                "banners": BannerSerializer(banners, many=True, context=ctx).data,
                "brands": BrandSerializer(brands, many=True, context=ctx).data,
                "categories": PartCategorySerializer(categories, many=True, context=ctx).data,
                "popular_parts": PartListSerializer(popular_parts, many=True, context=ctx).data,
                "recommended_parts": PartListSerializer(recommended_qs, many=True, context=ctx).data,
                "arriving_soon": UpcomingStockSerializer(
                    upcoming,
                    many=True,
                    context={**ctx, "notified_part_ids": notified_ids},
                ).data,
            }
        )


class GlobalSearchView(APIView):
    """Unified search across bike parts, brands, models, and categories."""

    permission_classes = [AllowAny]

    def get(self, request) -> Response:
        q = (request.query_params.get("q") or "").strip()
        ctx = {"request": request}
        user = request.user
        is_internal = bool(user.is_authenticated and (user.role in ("shopkeeper", "staff") or user.is_superuser))

        if not q:
            return Response({"parts": [], "brands": [], "models": [], "categories": []})

        parts_qs = (
            Part.objects.select_related("category")
            .prefetch_related("images", "variants", "upcoming_stocks", "compatible_variants")
            .filter(is_active=True)
            .exclude(availability="hidden")
        )
        part_filter = (
            Q(name__icontains=q)
            | Q(sku__icontains=q)
            | Q(part_number__icontains=q)
            | Q(oem_number__icontains=q)
            | Q(brand_name__icontains=q)
            | Q(category__name__icontains=q)
        )
        if is_internal:
            part_filter |= Q(shelf_no__icontains=q) | Q(rack_no__icontains=q) | Q(bin_no__icontains=q)
        parts = parts_qs.filter(part_filter).distinct()[:20]

        brands = Brand.objects.select_related("vehicle_type").filter(is_active=True, name__icontains=q)[:8]
        models = VehicleModel.objects.select_related("brand", "brand__vehicle_type").filter(
            is_active=True
        ).filter(Q(name__icontains=q) | Q(brand__name__icontains=q))[:12]
        categories = PartCategory.objects.filter(is_active=True, name__icontains=q)[:10]

        return Response(
            {
                "parts": PartListSerializer(parts, many=True, context=ctx).data,
                "brands": BrandSerializer(brands, many=True, context=ctx).data,
                "models": VehicleModelSerializer(models, many=True, context=ctx).data,
                "categories": PartCategorySerializer(categories, many=True, context=ctx).data,
            }
        )


class UpcomingStockListView(APIView):
    """Public list of arriving-soon two-wheeler spare parts."""

    permission_classes = [AllowAny]

    def get(self, request) -> Response:
        notified_ids: set[int] = set()
        if request.user.is_authenticated:
            notified_ids = set(
                NotifyMe.objects.filter(user=request.user).values_list("part_id", flat=True)
            )
        qs = (
            UpcomingStock.objects.select_related("part")
            .prefetch_related("part__images")
            .filter(status=UpcomingStockStatus.PENDING)
            .order_by("expected_date")
        )
        return Response(
            UpcomingStockSerializer(
                qs,
                many=True,
                context={"request": request, "notified_part_ids": notified_ids},
            ).data
        )


class NotifyMeView(APIView):
    """Subscribe or unsubscribe customer back-in-stock notifications."""

    permission_classes = [IsAuthenticated]

    def post(self, request) -> Response:
        part_id = request.data.get("part_id")
        if not part_id:
            return Response({"part_id": "part_id is required."}, status=status.HTTP_400_BAD_REQUEST)
        part = Part.objects.filter(id=part_id, is_active=True).first()
        if part is None:
            return Response({"detail": "Part not found."}, status=status.HTTP_404_NOT_FOUND)
        existing = NotifyMe.objects.filter(user=request.user, part=part).first()
        if existing is not None and str(request.data.get("toggle", "1")).lower() in ("1", "true"):
            existing.delete()
            return Response({"part_id": part.id, "notified": False, "message": "Removed stock alert."})
        NotifyMe.objects.get_or_create(user=request.user, part=part)
        return Response(
            {
                "part_id": part.id,
                "notified": True,
                "message": "You will be notified as soon as stock arrives!",
            },
            status=status.HTTP_201_CREATED,
        )


class CMSPageDetailView(APIView):
    """Fetch Terms, Privacy, Refund Policy, or About Us markdown/HTML content."""

    permission_classes = [AllowAny]

    def get(self, request, slug: str) -> Response:
        page = CMSPage.objects.filter(slug__iexact=slug).first()
        if page is None:
            return Response({"detail": "Page not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(CMSPageSerializer(page).data)


class ShopInfoView(APIView):
    """Public Arul Jothi showroom contact, WhatsApp, GSTIN & delivery settings."""

    permission_classes = [AllowAny]

    def get(self, request) -> Response:
        return Response(ShopSettingsSerializer(_get_shop_settings(), context={"request": request}).data)


class UpcomingStockViewSet(viewsets.ModelViewSet):
    """Admin CRUD for expected upcoming arrivals + automatic Notify Me alerts on receipt."""

    queryset = UpcomingStock.objects.select_related("part").prefetch_related("part__images")
    serializer_class = UpcomingStockSerializer
    permission_classes = [IsShopkeeperOrReadOnly]
    pagination_class = None

    @action(detail=True, methods=["post"], permission_classes=[IsShopkeeper], url_path="receive")
    def receive(self, request, pk=None) -> Response:
        with transaction.atomic():
            upcoming = self.get_object()
            if upcoming.status == UpcomingStockStatus.RECEIVED:
                return Response(
                    UpcomingStockSerializer(upcoming, context={"request": request}).data
                )
            part = Part.objects.select_for_update().get(pk=upcoming.part_id)
            before = part.stock
            after = before + upcoming.expected_qty
            part.stock = after
            part.availability = PartAvailability.IN_STOCK
            part.save(update_fields=["stock", "availability", "updated_at"])

            StockMovement.objects.create(
                part=part,
                qty_change=upcoming.expected_qty,
                stock_before=before,
                stock_after=after,
                reason=StockMovementReason.PURCHASE,
                reference_id=f"UPCOMING-{upcoming.id}",
                note=f"Received upcoming stock from {upcoming.supplier_name or 'supplier'}",
                actor=request.user,
            )
            upcoming.status = UpcomingStockStatus.RECEIVED
            upcoming.save(update_fields=["status"])

            # Alert every subscribed NotifyMe customer
            now = timezone.now()
            subs = list(NotifyMe.objects.select_related("user").filter(part=part, notified_at__isnull=True))
            if subs:
                Notification.objects.bulk_create(
                    [
                        Notification(
                            user=sub.user,
                            type="stock_arrival",
                            title=f"{part.name} is back in stock!",
                            body=f"{part.name} ({part.part_number or part.sku}) just arrived at Arul Jothi.",
                            data={"part_id": part.id},
                        )
                        for sub in subs
                    ]
                )
                NotifyMe.objects.filter(id__in=[s.id for s in subs]).update(notified_at=now)

        return Response(
            {
                "upcoming": UpcomingStockSerializer(upcoming, context={"request": request}).data,
                "notified_customers": len(subs),
                "new_stock": after,
            }
        )


class BannerViewSet(viewsets.ModelViewSet):
    queryset = Banner.objects.all()
    serializer_class = BannerSerializer
    permission_classes = [IsShopkeeperOrReadOnly]
    pagination_class = None


class CouponViewSet(viewsets.ModelViewSet):
    queryset = Coupon.objects.all()
    serializer_class = CouponSerializer
    permission_classes = [IsShopkeeper]
    pagination_class = None


class CMSPageViewSet(viewsets.ModelViewSet):
    queryset = CMSPage.objects.all()
    serializer_class = CMSPageSerializer
    permission_classes = [IsShopkeeperOrReadOnly]
    pagination_class = None


class ShopSettingsAdminView(APIView):
    permission_classes = [IsShopkeeper]

    def get(self, request) -> Response:
        return Response(ShopSettingsSerializer(_get_shop_settings(), context={"request": request}).data)

    def put(self, request) -> Response:
        shop = _get_shop_settings()
        serializer = ShopSettingsWriteSerializer(shop, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(ShopSettingsSerializer(shop, context={"request": request}).data)


class AdminFetchCatalogImagesView(APIView):
    """One-click Admin trigger to download/sync missing brand, bike & part images."""

    permission_classes = [IsShopkeeper]

    def post(self, request) -> Response:
        counts = sync_all_catalog_images()
        return Response({"status": "ok", "synced": counts})
