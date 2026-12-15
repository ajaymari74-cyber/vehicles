"""Catalog API views."""
import csv
from datetime import timedelta
from decimal import Decimal
from difflib import SequenceMatcher
from io import StringIO
import re

from django.core.cache import cache
from django.db import transaction
from django.db.models import Count, F, OuterRef, Q, Subquery, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.filters import PartFilter
from apps.catalog.models import (
    AuditLog,
    Banner,
    Brand,
    CMSPage,
    Coupon,
    NotifyMe,
    Part,
    PartAvailability,
    PartCategory,
    PartRequest,
    Review,
    ShopEnquiry,
    ShopSettings,
    UpcomingStock,
    UpcomingStockStatus,
    VehicleModel,
    VehicleType,
    VehicleVariant,
)
from apps.catalog.serializers import (
    AuditLogSerializer,
    BannerSerializer,
    BrandSerializer,
    CMSPageSerializer,
    CouponSerializer,
    PartCategorySerializer,
    PartDetailSerializer,
    PartImageSerializer,
    PartListSerializer,
    PartRequestSerializer,
    PartWriteSerializer,
    ReviewSerializer,
    ShopEnquirySerializer,
    ShopSettingsSerializer,
    ShopSettingsWriteSerializer,
    UpcomingStockSerializer,
    VehicleModelSerializer,
    VehicleTypeSerializer,
    VehicleVariantSerializer,
)
from apps.catalog.services import (
    create_or_update_part,
    fetch_images_for_catalog,
    seed_indian_catalog,
    upload_part_image,
)
from apps.core.permissions import IsShopkeeper, IsShopkeeperOrReadOnly, IsShopkeeperOrStaff
from apps.inventory.models import StockMovement, StockMovementReason
from apps.notifications.models import Notification
from apps.orders.models import GarageVehicle


def _is_internal_user(user) -> bool:
    return bool(
        user
        and user.is_authenticated
        and (user.role in ("admin", "shopkeeper", "staff") or user.is_superuser)
    )


def bump_catalog_cache() -> None:
    try:
        ver = int(cache.get("catalog:ver") or 1)
        cache.set("catalog:ver", ver + 1, 3600)
    except Exception:
        pass


def _catalog_cache_key(prefix: str, request) -> str:
    ver = cache.get("catalog:ver") or 1
    host = request.get_host()
    scheme = request.scheme
    qs = request.META.get("QUERY_STRING", "")
    return f"catalog:v{ver}:{prefix}:{scheme}:{host}:{qs}"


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
        qs = Brand.objects.select_related("vehicle_type").annotate(model_count_annotated=Count("models"))
        if _is_internal_user(user):
            return qs.order_by("sort_order", "name")
        return qs.filter(is_active=True).order_by("sort_order", "name")

    def list(self, request, *args, **kwargs) -> Response:
        if _is_internal_user(request.user):
            return super().list(request, *args, **kwargs)
        key = _catalog_cache_key("brands", request)
        cached = cache.get(key)
        if cached is not None:
            return Response(cached)
        resp = super().list(request, *args, **kwargs)
        if resp.status_code == 200:
            cache.set(key, resp.data, 60)
        return resp

    def perform_create(self, serializer) -> None:
        super().perform_create(serializer)
        bump_catalog_cache()

    def perform_update(self, serializer) -> None:
        super().perform_update(serializer)
        bump_catalog_cache()

    def perform_destroy(self, instance) -> None:
        super().perform_destroy(instance)
        bump_catalog_cache()

    @extend_schema(summary="List vehicle models belonging to a brand (optional segment filter)")
    @action(detail=True, methods=["get"], permission_classes=[AllowAny], url_path="models")
    def models(self, request, pk=None) -> Response:
        brand = self.get_object()
        qs = VehicleModel.objects.select_related("brand", "brand__vehicle_type").filter(
            brand=brand,
            is_active=True,
        )
        segment = (request.query_params.get("segment") or "").strip()
        if segment and segment.lower() != "all":
            qs = qs.filter(segment__iexact=segment)
        return Response(VehicleModelSerializer(qs, many=True, context=self.get_serializer_context()).data)


class VehicleModelViewSet(viewsets.ModelViewSet):
    queryset = VehicleModel.objects.select_related("brand", "brand__vehicle_type")
    serializer_class = VehicleModelSerializer
    permission_classes = [IsShopkeeperOrReadOnly]
    filterset_fields = ["brand", "brand__vehicle_type", "segment"]
    search_fields = ["name", "brand__name", "segment"]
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
        base = PartCategory.objects.annotate(subcat_count_annotated=Count("subcategories"))
        if _is_internal_user(user):
            qs = base.order_by("sort_order", "name")
        else:
            qs = base.filter(is_active=True).order_by("sort_order", "name")
        parent_param = self.request.query_params.get("parent")
        if parent_param in ("null", "none", "0", ""):
            if parent_param is not None:
                return qs.filter(parent__isnull=True)
        return qs

    def list(self, request, *args, **kwargs) -> Response:
        if _is_internal_user(request.user):
            return super().list(request, *args, **kwargs)
        key = _catalog_cache_key("categories", request)
        cached = cache.get(key)
        if cached is not None:
            return Response(cached)
        resp = super().list(request, *args, **kwargs)
        if resp.status_code == 200:
            cache.set(key, resp.data, 60)
        return resp

    def perform_create(self, serializer) -> None:
        super().perform_create(serializer)
        bump_catalog_cache()

    def perform_update(self, serializer) -> None:
        super().perform_update(serializer)
        bump_catalog_cache()

    def perform_destroy(self, instance) -> None:
        super().perform_destroy(instance)
        bump_catalog_cache()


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
        since = timezone.now() - timedelta(days=30)
        sold_subquery = (
            StockMovement.objects.filter(
                part=OuterRef("pk"),
                qty_change__lt=0,
                created_at__gte=since,
            )
            .values("part")
            .annotate(total=Sum("qty_change"))
            .values("total")[:1]
        )
        qs = (
            Part.objects.select_related("category", "category__parent", "supplier")
            .prefetch_related(
                "images",
                "variants",
                "upcoming_stocks",
                "compatible_models__brand",
                "compatible_variants__model__brand",
                "compatibilities__variant__model__brand__vehicle_type",
            )
            .annotate(sold_30d_annotated=Coalesce(Subquery(sold_subquery), 0))
            .all()
        )
        user = self.request.user
        if not _is_internal_user(user):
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
        model_param = self.request.query_params.get("model")
        if model_param and model_param.isdigit():
            ctx["model_id"] = int(model_param)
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

        now_dt = timezone.now()
        banners = (
            Banner.objects.filter(is_active=True)
            .filter(Q(starts_at__isnull=True) | Q(starts_at__lte=now_dt))
            .filter(Q(ends_at__isnull=True) | Q(ends_at__gte=now_dt))
            .order_by("sort_order", "id")
        )
        brands = (
            Brand.objects.select_related("vehicle_type")
            .annotate(model_count_annotated=Count("models"))
            .filter(is_active=True)
            .order_by("sort_order", "name")
        )
        categories = (
            PartCategory.objects.annotate(subcat_count_annotated=Count("subcategories"))
            .filter(parent__isnull=True, is_active=True)
            .order_by("sort_order", "name")
        )

        base_parts = (
            Part.objects.select_related("category")
            .prefetch_related(
                "images",
                "variants",
                "upcoming_stocks",
                "compatible_models__brand",
                "compatible_variants__model__brand",
            )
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
            UpcomingStock.objects.select_related("part", "part__supplier", "part__category")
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


SEARCH_ALIASES: dict[str, list[str]] = {
    "tire": ["tyre", "tyres"],
    "tyre": ["tire", "tyres"],
    "oil": ["engine oil", "lubricant", "10w-30", "10w-40", "20w-40"],
    "chain set": ["chain", "sprocket"],
    "leg guard": ["crash guard"],
    "vilakku": ["headlight", "bulb", "lamp"],
    "thadai": ["brake", "pad", "shoe"],
    "mirror": ["rear-view mirror", "bar-end mirror"],
}


def _normalize_search_tokens(raw_q: str) -> tuple[list[str], str | None]:
    cleaned = raw_q.strip()
    low = cleaned.lower()
    # Extract rack/shelf shorthand like "rack 4" -> "R-04", "shelf a12" -> "A-12"
    loc_token: str | None = None
    m_rack = re.search(r"rack\s*[-#]?\s*0?(\d{1,2})", low)
    if m_rack:
        loc_token = f"R-{int(m_rack.group(1)):02d}"
    m_shelf = re.search(r"shelf\s*[-#]?\s*([a-g])\s*[- ]?(\d{1,2})", low)
    if m_shelf:
        loc_token = f"{m_shelf.group(1).upper()}-{int(m_shelf.group(2)):02d}"
    elif re.fullmatch(r"[a-g]\s*-?\s*\d{1,2}", low):
        letter = low[0].upper()
        num = int(re.sub(r"\D", "", low))
        loc_token = f"{letter}-{num:02d}"

    tokens = [t for t in re.split(r"\s+", low) if len(t) >= 2]
    expanded = list(tokens)
    for tk in tokens:
        for k, vals in SEARCH_ALIASES.items():
            if tk == k:
                expanded.extend(vals[:2])
    return expanded, loc_token


class GlobalSearchView(APIView):
    """Unified grouped search across products, models, brands, categories, and shop locations."""

    permission_classes = [AllowAny]

    def get(self, request) -> Response:
        q = (request.query_params.get("q") or "").strip()
        ctx = {"request": request}
        user = request.user
        is_internal = bool(
            user.is_authenticated and (user.role in ("admin", "shopkeeper", "staff") or user.is_superuser)
        )

        if not q:
            return Response(
                {"parts": [], "brands": [], "models": [], "categories": [], "locations": []}
            )

        tokens, loc_token = _normalize_search_tokens(q)
        parts_qs = (
            Part.objects.select_related("category", "category__parent", "supplier")
            .prefetch_related(
                "images",
                "variants",
                "upcoming_stocks",
                "compatible_models__brand",
                "compatible_variants__model__brand",
            )
            .filter(is_active=True)
            .exclude(availability="hidden")
        )

        # Filter optional quick availability tags
        avail = (request.query_params.get("availability") or "").strip()
        if avail == "low_stock":
            parts_qs = parts_qs.filter(stock__lte=F("low_stock_threshold"), stock__gt=0)
        elif avail == "out_of_stock":
            parts_qs = parts_qs.filter(stock=0)
        elif avail == "in_stock":
            parts_qs = parts_qs.filter(stock__gt=0)

        # Direct substring + token matching (e.g. "splendor tyre")
        direct_q = (
            Q(name__icontains=q)
            | Q(sku__icontains=q)
            | Q(part_number__icontains=q)
            | Q(oem_number__icontains=q)
            | Q(barcode__icontains=q)
            | Q(brand_name__icontains=q)
            | Q(category__name__icontains=q)
            | Q(compatible_models__name__icontains=q)
            | Q(compatible_models__brand__name__icontains=q)
        )
        if is_internal:
            direct_q |= Q(shelf_no__icontains=q) | Q(rack_no__icontains=q) | Q(bin_no__icontains=q)
            if loc_token:
                direct_q |= Q(shelf_no__iexact=loc_token) | Q(rack_no__iexact=loc_token)

        parts = list(parts_qs.filter(direct_q).distinct()[:25])

        # Multi-token intent fallback ("splendor tyre" -> parts matching splendor AND tyre/category)
        if not parts and len(tokens) >= 2:
            q_acc = Q()
            matched_models = VehicleModel.objects.filter(
                Q(name__icontains=tokens[0]) | Q(brand__name__icontains=tokens[0])
            ).values_list("id", flat=True)
            if matched_models:
                q_acc = Q(compatible_models__id__in=list(matched_models))
                cat_q = Q()
                for tk in tokens[1:]:
                    cat_q |= Q(name__icontains=tk) | Q(category__name__icontains=tk)
                parts = list(parts_qs.filter(q_acc & cat_q).distinct()[:25])

        brands = list(
            Brand.objects.select_related("vehicle_type")
            .annotate(model_count_annotated=Count("models"))
            .filter(is_active=True, name__icontains=q)[:8]
        )
        models = list(
            VehicleModel.objects.select_related("brand", "brand__vehicle_type")
            .filter(is_active=True)
            .filter(Q(name__icontains=q) | Q(brand__name__icontains=q) | Q(segment__icontains=q))[:12]
        )
        categories = list(
            PartCategory.objects.annotate(subcat_count_annotated=Count("subcategories"))
            .filter(is_active=True, name__icontains=q)[:10]
        )

        # Typo-tolerant fuzzy fallback ("spendor" -> "Splendor Plus")
        if not parts and not models and not brands and len(q) >= 4:
            all_models = list(
                VehicleModel.objects.select_related("brand", "brand__vehicle_type")
                .filter(is_active=True)[:600]
            )
            scored_models = sorted(
                all_models,
                key=lambda m: SequenceMatcher(None, q.lower(), m.name.lower()).ratio(),
                reverse=True,
            )
            models = [
                m
                for m in scored_models[:6]
                if SequenceMatcher(None, q.lower(), m.name.lower()).ratio() >= 0.58
            ]
            if models:
                parts = list(parts_qs.filter(compatible_models__id=models[0].id).distinct()[:15])

        locations: list[dict] = []
        if is_internal:
            loc_parts = parts if loc_token else []
            if loc_token and not loc_parts:
                loc_parts = list(
                    parts_qs.filter(Q(shelf_no__iexact=loc_token) | Q(rack_no__iexact=loc_token))[:20]
                )
            seen_locs: set[tuple[str, str]] = set()
            for p in loc_parts or parts:
                if not p.shelf_no and not p.rack_no:
                    continue
                key = (p.shelf_no, p.rack_no)
                if key not in seen_locs:
                    seen_locs.add(key)
                    locations.append(
                        {
                            "shelf_no": p.shelf_no,
                            "rack_no": p.rack_no,
                            "bin_no": p.bin_no,
                            "sample_part": p.name,
                        }
                    )

        return Response(
            {
                "parts": PartListSerializer(parts, many=True, context=ctx).data,
                "brands": BrandSerializer(brands, many=True, context=ctx).data,
                "models": VehicleModelSerializer(models, many=True, context=ctx).data,
                "categories": PartCategorySerializer(categories, many=True, context=ctx).data,
                "locations": locations,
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
            UpcomingStock.objects.select_related("part", "part__supplier", "part__category")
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

    def get_queryset(self):
        qs = Banner.objects.all()
        user = getattr(self.request, "user", None)
        if user and user.is_authenticated and getattr(user, "role", None) in ("shopkeeper", "admin"):
            return qs
        now_dt = timezone.now()
        return qs.filter(is_active=True).filter(
            Q(starts_at__isnull=True) | Q(starts_at__lte=now_dt)
        ).filter(Q(ends_at__isnull=True) | Q(ends_at__gte=now_dt))


class ShopEnquiryView(APIView):
    """Rate-limited public contact enquiry & account deletion request endpoint."""

    permission_classes = [AllowAny]

    def post(self, request) -> Response:
        from apps.core.throttles import AuthRateThrottle

        throttle = AuthRateThrottle()
        if not throttle.allow_request(request, self):
            return Response(
                {"detail": "Too many enquiries sent. Please try again later."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        serializer = ShopEnquirySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        enquiry = serializer.save(
            user=request.user if request.user.is_authenticated else None,
        )
        return Response(ShopEnquirySerializer(enquiry).data, status=status.HTTP_201_CREATED)


class ShopEnquiryListView(APIView):
    """Admin list of customer enquiries and deletion requests."""

    permission_classes = [IsShopkeeper]

    def get(self, request) -> Response:
        qs = ShopEnquiry.objects.all()[:100]
        return Response(ShopEnquirySerializer(qs, many=True).data)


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
    """One-click Admin trigger to download/sync real brand, bike & part images."""

    permission_classes = [IsShopkeeper]

    def post(self, request) -> Response:
        only_failed = str(request.data.get("only_failed", "")).lower() in ("1", "true", "yes")
        force = str(request.data.get("force", "")).lower() in ("1", "true", "yes")
        allow_remote = str(request.data.get("remote", "1")).lower() not in ("0", "false", "no")
        counts = fetch_images_for_catalog(
            allow_remote=allow_remote,
            force=force,
            only_failed=only_failed,
        )
        bump_catalog_cache()
        return Response({"status": "ok", "synced": counts})


class AdminSeedCatalogView(APIView):
    """Admin one-click setup: load 23 brands, 223 models, 10 categories, 142 sub-categories & starter parts."""

    permission_classes = [IsShopkeeper]

    def post(self, request) -> Response:
        with_images = str(request.data.get("images", "0")).lower() in ("1", "true", "yes")
        stats = seed_indian_catalog(fetch_images=with_images)
        bump_catalog_cache()
        return Response({"status": "ok", "stats": stats})


class AdminImageIssuesView(APIView):
    """List brands, bike models, categories, and parts whose image_status != ok."""

    permission_classes = [IsShopkeeper]

    def get(self, request) -> Response:
        ctx = {"request": request}
        brands = Brand.objects.exclude(image_status="ok")[:30]
        models = VehicleModel.objects.select_related("brand").exclude(image_status="ok")[:60]
        categories = PartCategory.objects.exclude(image_status="ok")[:40]
        parts = Part.objects.select_related("category").prefetch_related("images").exclude(
            image_status="ok"
        )[:60]
        return Response(
            {
                "brands": BrandSerializer(brands, many=True, context=ctx).data,
                "models": VehicleModelSerializer(models, many=True, context=ctx).data,
                "categories": PartCategorySerializer(categories, many=True, context=ctx).data,
                "parts": PartListSerializer(parts, many=True, context=ctx).data,
            }
        )


class PartRequestViewSet(viewsets.ModelViewSet):
    """Customer/staff demand requests ('No result? Request this part')."""

    queryset = PartRequest.objects.select_related("requested_by", "part").all()
    serializer_class = PartRequestSerializer
    permission_classes = [AllowAny]
    pagination_class = None

    def get_permissions(self):
        if self.action in ("update", "partial_update", "destroy"):
            return [IsShopkeeper()]
        if self.action == "list":
            return [IsShopkeeperOrStaff()]
        return [AllowAny()]

    def create(self, request, *args, **kwargs) -> Response:
        query_text = str(request.data.get("query_text", "")).strip()
        if not query_text:
            return Response(
                {"query_text": "Describe the requested bike part."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        phone = str(request.data.get("customer_phone", "")).strip()
        note = str(request.data.get("note", "")).strip()
        part_id = request.data.get("part_id")
        existing = PartRequest.objects.filter(query_text__iexact=query_text, status="open").first()
        if existing is not None:
            existing.request_count += 1
            if note:
                existing.note = note
            if phone and not existing.customer_phone:
                existing.customer_phone = phone
            existing.save(update_fields=["request_count", "note", "customer_phone", "updated_at"])
            return Response(PartRequestSerializer(existing).data, status=status.HTTP_200_OK)

        req = PartRequest.objects.create(
            query_text=query_text,
            part_id=part_id if part_id else None,
            requested_by=request.user if request.user.is_authenticated else None,
            customer_phone=phone or (request.user.phone if request.user.is_authenticated else ""),
            note=note,
        )
        return Response(PartRequestSerializer(req).data, status=status.HTTP_201_CREATED)


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only Admin audit trail for price, stock, and location changes."""

    queryset = AuditLog.objects.select_related("actor").all()[:200]
    serializer_class = AuditLogSerializer
    permission_classes = [IsShopkeeper]
    pagination_class = None
