"""Catalog API views."""
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.catalog.filters import PartFilter
from apps.catalog.models import (
    Brand,
    Part,
    PartCategory,
    VehicleModel,
    VehicleType,
    VehicleVariant,
)
from apps.catalog.serializers import (
    BrandSerializer,
    PartCategorySerializer,
    PartDetailSerializer,
    PartImageSerializer,
    PartListSerializer,
    PartWriteSerializer,
    VehicleModelSerializer,
    VehicleTypeSerializer,
    VehicleVariantSerializer,
)
from apps.catalog.services import create_or_update_part, upload_part_image
from apps.core.permissions import IsShopkeeper, IsShopkeeperOrReadOnly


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
    queryset = PartCategory.objects.all()
    serializer_class = PartCategorySerializer
    permission_classes = [IsShopkeeperOrReadOnly]
    filterset_fields = ["parent"]
    pagination_class = None


class PartViewSet(viewsets.ModelViewSet):
    permission_classes = [IsShopkeeperOrReadOnly]
    filterset_class = PartFilter
    search_fields = ["name", "sku", "oem_number", "barcode", "brand_name", "description"]
    ordering_fields = ["price", "stock", "created_at", "name"]
    ordering = ["-created_at"]

    def get_queryset(self):
        qs = (
            Part.objects.select_related("category")
            .prefetch_related(
                "images",
                "compatible_variants",
                "compatibilities__variant__model__brand__vehicle_type",
            )
            .all()
        )
        user = self.request.user
        if not (user.is_authenticated and user.role in ("shopkeeper", "staff")):
            qs = qs.filter(is_active=True)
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
