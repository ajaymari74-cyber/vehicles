"""Catalog serializers."""
from rest_framework import serializers

from apps.catalog.models import (
    Brand,
    Part,
    PartCategory,
    PartCompatibility,
    PartImage,
    VehicleModel,
    VehicleType,
    VehicleVariant,
)


def _abs_url(context: dict, url: str) -> str:
    if not url:
        return ""
    request = context.get("request")
    if request is not None and url.startswith("/"):
        return request.build_absolute_uri(url)
    return url


class VehicleTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = VehicleType
        fields = ["id", "name", "slug", "icon", "sort_order"]


class BrandSerializer(serializers.ModelSerializer):
    vehicle_type_name = serializers.CharField(source="vehicle_type.name", read_only=True)
    logo_url = serializers.SerializerMethodField()

    class Meta:
        model = Brand
        fields = ["id", "vehicle_type", "vehicle_type_name", "name", "slug", "logo_url", "is_active"]

    def get_logo_url(self, obj: Brand) -> str:
        return _abs_url(self.context, obj.logo_url)


class VehicleModelSerializer(serializers.ModelSerializer):
    brand_name = serializers.CharField(source="brand.name", read_only=True)
    vehicle_type_id = serializers.IntegerField(source="brand.vehicle_type_id", read_only=True)
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = VehicleModel
        fields = ["id", "brand", "brand_name", "vehicle_type_id", "name", "slug", "image_url"]

    def get_image_url(self, obj: VehicleModel) -> str:
        return _abs_url(self.context, obj.image_url)


class VehicleVariantSerializer(serializers.ModelSerializer):
    model_name = serializers.CharField(source="model.name", read_only=True)
    brand_name = serializers.CharField(source="model.brand.name", read_only=True)
    vehicle_type_name = serializers.CharField(
        source="model.brand.vehicle_type.name",
        read_only=True,
    )
    model_image_url = serializers.SerializerMethodField()

    class Meta:
        model = VehicleVariant
        fields = [
            "id",
            "model",
            "model_name",
            "brand_name",
            "vehicle_type_name",
            "model_image_url",
            "name",
            "year_from",
            "year_to",
            "fuel_type",
            "engine_cc",
        ]

    def get_model_image_url(self, obj: VehicleVariant) -> str:
        return _abs_url(self.context, obj.model.image_url)


class PartCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = PartCategory
        fields = ["id", "parent", "name", "slug", "icon", "sort_order"]


class PartImageSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()

    class Meta:
        model = PartImage
        fields = ["id", "url", "sort_order", "is_primary"]

    def get_url(self, obj: PartImage) -> str:
        return _abs_url(self.context, obj.resolved_url)


class PartCompatibilitySerializer(serializers.ModelSerializer):
    variant_detail = VehicleVariantSerializer(source="variant", read_only=True)

    class Meta:
        model = PartCompatibility
        fields = ["id", "variant", "variant_detail", "notes"]


class PartListSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)
    primary_image = serializers.SerializerMethodField()
    is_low_stock = serializers.BooleanField(read_only=True)
    is_compatible = serializers.SerializerMethodField()

    class Meta:
        model = Part
        fields = [
            "id",
            "category",
            "category_name",
            "brand_name",
            "name",
            "sku",
            "oem_number",
            "barcode",
            "price",
            "mrp",
            "gst_rate",
            "hsn_code",
            "stock",
            "low_stock_threshold",
            "is_low_stock",
            "warranty_months",
            "is_featured",
            "is_active",
            "primary_image",
            "is_compatible",
        ]

    def get_primary_image(self, obj: Part) -> str:
        images = list(obj.images.all())
        for img in images:
            if img.is_primary and img.resolved_url:
                return _abs_url(self.context, img.resolved_url)
        return _abs_url(self.context, images[0].resolved_url) if images else ""

    def get_is_compatible(self, obj: Part) -> bool | None:
        variant_id = self.context.get("variant_id")
        if not variant_id:
            return None
        return any(v.id == variant_id for v in obj.compatible_variants.all())


class PartDetailSerializer(PartListSerializer):
    images = PartImageSerializer(many=True, read_only=True)
    compatibilities = PartCompatibilitySerializer(many=True, read_only=True)

    class Meta(PartListSerializer.Meta):
        fields = PartListSerializer.Meta.fields + [
            "description",
            "cost_price",
            "images",
            "compatibilities",
            "created_at",
            "updated_at",
        ]


class PartWriteSerializer(serializers.ModelSerializer):
    compatible_variant_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        write_only=True,
    )

    class Meta:
        model = Part
        fields = [
            "id",
            "category",
            "brand_name",
            "name",
            "sku",
            "oem_number",
            "barcode",
            "description",
            "price",
            "mrp",
            "cost_price",
            "gst_rate",
            "hsn_code",
            "stock",
            "low_stock_threshold",
            "warranty_months",
            "is_featured",
            "is_active",
            "compatible_variant_ids",
        ]

    def validate(self, attrs: dict) -> dict:
        price = attrs.get("price", getattr(self.instance, "price", None))
        mrp = attrs.get("mrp", getattr(self.instance, "mrp", None))
        if price is not None and mrp is not None and price > mrp:
            raise serializers.ValidationError({"price": "Selling price cannot exceed MRP."})
        return attrs
