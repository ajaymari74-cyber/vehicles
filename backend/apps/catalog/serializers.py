"""Catalog serializers."""
from rest_framework import serializers

from apps.catalog.models import (
    Banner,
    Brand,
    CMSPage,
    Coupon,
    Part,
    PartCategory,
    PartCompatibility,
    PartImage,
    PartVariant,
    Review,
    ShopSettings,
    UpcomingStock,
    UpcomingStockStatus,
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
    model_count = serializers.IntegerField(source="models.count", read_only=True)

    class Meta:
        model = Brand
        fields = [
            "id",
            "vehicle_type",
            "vehicle_type_name",
            "name",
            "slug",
            "logo_url",
            "sort_order",
            "model_count",
            "is_active",
        ]

    def get_logo_url(self, obj: Brand) -> str:
        return _abs_url(self.context, obj.resolved_logo_url)


class VehicleModelSerializer(serializers.ModelSerializer):
    brand_name = serializers.CharField(source="brand.name", read_only=True)
    vehicle_type_id = serializers.IntegerField(source="brand.vehicle_type_id", read_only=True)
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = VehicleModel
        fields = [
            "id",
            "brand",
            "brand_name",
            "vehicle_type_id",
            "name",
            "slug",
            "engine_cc",
            "year_from",
            "year_to",
            "image_url",
            "is_active",
        ]

    def get_image_url(self, obj: VehicleModel) -> str:
        return _abs_url(self.context, obj.resolved_image_url)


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
        return _abs_url(self.context, obj.model.resolved_image_url)


class PartCategorySerializer(serializers.ModelSerializer):
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = PartCategory
        fields = ["id", "parent", "name", "slug", "icon", "image_url", "sort_order", "is_active"]

    def get_image_url(self, obj: PartCategory) -> str:
        return _abs_url(self.context, obj.image_url)


class PartVariantSerializer(serializers.ModelSerializer):
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = PartVariant
        fields = ["id", "label", "sku", "price", "stock", "image_url"]

    def get_image_url(self, obj: PartVariant) -> str:
        return _abs_url(self.context, obj.image_url)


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
    variants = PartVariantSerializer(many=True, read_only=True)
    upcoming_arrival = serializers.SerializerMethodField()

    class Meta:
        model = Part
        fields = [
            "id",
            "category",
            "category_name",
            "brand_name",
            "name",
            "sku",
            "part_number",
            "oem_number",
            "barcode",
            "price",
            "mrp",
            "gst_rate",
            "hsn_code",
            "stock",
            "low_stock_threshold",
            "is_low_stock",
            "availability",
            "warranty_months",
            "is_featured",
            "is_active",
            "shelf_no",
            "rack_no",
            "bin_no",
            "warehouse_notes",
            "primary_image",
            "is_compatible",
            "variants",
            "upcoming_arrival",
        ]

    def to_representation(self, instance: Part) -> dict:
        data = super().to_representation(instance)
        request = self.context.get("request")
        user = getattr(request, "user", None)
        is_internal = bool(
            user and user.is_authenticated and (user.role in ("shopkeeper", "staff") or user.is_superuser)
        )
        if not is_internal:
            for hidden_key in ("shelf_no", "rack_no", "bin_no", "warehouse_notes", "cost_price"):
                data.pop(hidden_key, None)
        return data

    def get_upcoming_arrival(self, obj: Part) -> dict | None:
        pending = (
            obj.upcoming_stocks.filter(status=UpcomingStockStatus.PENDING)
            .order_by("expected_date")
            .first()
        )
        if pending is None:
            return None
        return {
            "id": pending.id,
            "expected_qty": pending.expected_qty,
            "expected_date": pending.expected_date.isoformat(),
        }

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


class ReviewSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source="user.name", read_only=True)

    class Meta:
        model = Review
        fields = ["id", "user_name", "rating", "comment", "created_at"]


class PartDetailSerializer(PartListSerializer):
    images = PartImageSerializer(many=True, read_only=True)
    compatibilities = PartCompatibilitySerializer(many=True, read_only=True)
    reviews = ReviewSerializer(many=True, read_only=True)

    class Meta(PartListSerializer.Meta):
        fields = PartListSerializer.Meta.fields + [
            "description",
            "specs",
            "cost_price",
            "images",
            "compatibilities",
            "reviews",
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
            "part_number",
            "oem_number",
            "barcode",
            "description",
            "specs",
            "price",
            "mrp",
            "cost_price",
            "gst_rate",
            "hsn_code",
            "stock",
            "low_stock_threshold",
            "warranty_months",
            "availability",
            "shelf_no",
            "rack_no",
            "bin_no",
            "warehouse_notes",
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


class BannerSerializer(serializers.ModelSerializer):
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = Banner
        fields = [
            "id",
            "title",
            "subtitle",
            "image_url",
            "link_type",
            "link_value",
            "sort_order",
            "is_active",
        ]

    def get_image_url(self, obj: Banner) -> str:
        return _abs_url(self.context, obj.image_url)


class UpcomingStockSerializer(serializers.ModelSerializer):
    part_name = serializers.CharField(source="part.name", read_only=True)
    sku = serializers.CharField(source="part.sku", read_only=True)
    part_number = serializers.CharField(source="part.part_number", read_only=True)
    brand_name = serializers.CharField(source="part.brand_name", read_only=True)
    price = serializers.DecimalField(source="part.price", max_digits=12, decimal_places=2, read_only=True)
    mrp = serializers.DecimalField(source="part.mrp", max_digits=12, decimal_places=2, read_only=True)
    primary_image = serializers.SerializerMethodField()
    is_notified = serializers.SerializerMethodField()

    class Meta:
        model = UpcomingStock
        fields = [
            "id",
            "part",
            "part_name",
            "sku",
            "part_number",
            "brand_name",
            "price",
            "mrp",
            "primary_image",
            "expected_qty",
            "expected_date",
            "supplier_name",
            "status",
            "notes",
            "is_notified",
        ]

    def get_primary_image(self, obj: UpcomingStock) -> str:
        images = list(obj.part.images.all())
        for img in images:
            if img.is_primary and img.resolved_url:
                return _abs_url(self.context, img.resolved_url)
        return _abs_url(self.context, images[0].resolved_url) if images else ""

    def get_is_notified(self, obj: UpcomingStock) -> bool:
        notified_ids = self.context.get("notified_part_ids")
        if notified_ids is not None:
            return obj.part_id in notified_ids
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            return obj.part.notify_requests.filter(user=request.user).exists()
        return False


class CMSPageSerializer(serializers.ModelSerializer):
    class Meta:
        model = CMSPage
        fields = ["id", "slug", "title", "content", "updated_at"]


class ShopSettingsSerializer(serializers.ModelSerializer):
    logo_url = serializers.SerializerMethodField()

    class Meta:
        model = ShopSettings
        fields = [
            "id",
            "name",
            "tagline",
            "address",
            "phone",
            "whatsapp",
            "email",
            "gstin",
            "hours",
            "delivery_fee",
            "free_delivery_above",
            "logo_url",
            "social_links",
            "updated_at",
        ]

    def get_logo_url(self, obj: ShopSettings) -> str:
        return _abs_url(self.context, obj.logo_url)


class ShopSettingsWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = ShopSettings
        fields = [
            "name",
            "tagline",
            "address",
            "phone",
            "whatsapp",
            "email",
            "gstin",
            "hours",
            "delivery_fee",
            "free_delivery_above",
            "logo_url",
            "social_links",
        ]


class CouponSerializer(serializers.ModelSerializer):
    class Meta:
        model = Coupon
        fields = [
            "id",
            "code",
            "discount_type",
            "value",
            "min_amount",
            "max_discount",
            "expires_at",
            "usage_limit",
            "used_count",
            "is_active",
        ]
        read_only_fields = ["id", "used_count"]
