"""Catalog serializers."""
from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone
from rest_framework import serializers

from apps.catalog.models import (
    AuditLog,
    Banner,
    Brand,
    CMSPage,
    Coupon,
    LocationHistory,
    Part,
    PartCategory,
    PartCompatibility,
    PartImage,
    PartRequest,
    PartVariant,
    Review,
    ShopEnquiry,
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
    model_count = serializers.SerializerMethodField()

    class Meta:
        model = Brand
        fields = [
            "id",
            "vehicle_type",
            "vehicle_type_name",
            "name",
            "slug",
            "logo_url",
            "image_credit",
            "image_status",
            "sort_order",
            "model_count",
            "is_active",
        ]

    def get_model_count(self, obj: Brand) -> int:
        if hasattr(obj, "model_count_annotated"):
            return int(obj.model_count_annotated)
        return obj.models.count()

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
            "segment",
            "engine_cc",
            "year_from",
            "year_to",
            "image_url",
            "image_credit",
            "image_status",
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
    subcategory_count = serializers.SerializerMethodField()

    class Meta:
        model = PartCategory
        fields = [
            "id",
            "parent",
            "name",
            "slug",
            "icon",
            "image_url",
            "image_credit",
            "image_status",
            "subcategory_count",
            "sort_order",
            "is_active",
        ]

    def get_subcategory_count(self, obj: PartCategory) -> int:
        if hasattr(obj, "subcat_count_annotated"):
            return int(obj.subcat_count_annotated)
        return len(obj.subcategories.all())

    def get_image_url(self, obj: PartCategory) -> str:
        return _abs_url(self.context, obj.image_url)


class PartVariantSerializer(serializers.ModelSerializer):
    image_url = serializers.SerializerMethodField()
    in_stock = serializers.SerializerMethodField()

    class Meta:
        model = PartVariant
        fields = ["id", "label", "sku", "price", "stock", "in_stock", "image_url"]

    def get_in_stock(self, obj: PartVariant) -> bool:
        return obj.stock > 0

    def get_image_url(self, obj: PartVariant) -> str:
        return _abs_url(self.context, obj.image_url)

    def to_representation(self, instance: PartVariant) -> dict:
        data = super().to_representation(instance)
        request = self.context.get("request")
        user = getattr(request, "user", None)
        is_internal = bool(
            user and user.is_authenticated and (user.role in ("admin", "shopkeeper", "staff") or user.is_superuser)
        )
        if not is_internal:
            data.pop("stock", None)
        return data


class PartImageSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()
    thumb_url = serializers.SerializerMethodField()
    card_url = serializers.SerializerMethodField()
    detail_url = serializers.SerializerMethodField()

    class Meta:
        model = PartImage
        fields = [
            "id",
            "url",
            "thumb_url",
            "card_url",
            "detail_url",
            "image_credit",
            "image_status",
            "sort_order",
            "is_primary",
        ]

    def get_url(self, obj: PartImage) -> str:
        return _abs_url(self.context, obj.resolved_url)

    def get_thumb_url(self, obj: PartImage) -> str:
        return _abs_url(self.context, obj.thumb_url or obj.resolved_url)

    def get_card_url(self, obj: PartImage) -> str:
        return _abs_url(self.context, obj.card_url or obj.resolved_url)

    def get_detail_url(self, obj: PartImage) -> str:
        return _abs_url(self.context, obj.detail_url or obj.resolved_url)


class PartCompatibilitySerializer(serializers.ModelSerializer):
    variant_detail = VehicleVariantSerializer(source="variant", read_only=True)

    class Meta:
        model = PartCompatibility
        fields = ["id", "variant", "variant_detail", "notes"]


class PartListSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)
    primary_image = serializers.SerializerMethodField()
    is_low_stock = serializers.BooleanField(read_only=True)
    in_stock = serializers.SerializerMethodField()
    stock_status = serializers.SerializerMethodField()
    stock_label = serializers.SerializerMethodField()
    is_compatible = serializers.SerializerMethodField()
    variants = PartVariantSerializer(many=True, read_only=True)
    upcoming_arrival = serializers.SerializerMethodField()
    compatible_model_names = serializers.SerializerMethodField()
    discount_percent = serializers.SerializerMethodField()
    savings_amount = serializers.SerializerMethodField()
    margin_percent = serializers.SerializerMethodField()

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
            "cost_price",
            "price",
            "mrp",
            "margin_percent",
            "discount_percent",
            "savings_amount",
            "gst_rate",
            "hsn_code",
            "stock",
            "low_stock_threshold",
            "reorder_level",
            "is_low_stock",
            "in_stock",
            "stock_status",
            "stock_label",
            "availability",
            "warranty_months",
            "is_featured",
            "is_active",
            "is_demo",
            "shelf_no",
            "rack_no",
            "bin_no",
            "warehouse_notes",
            "image_credit",
            "image_status",
            "primary_image",
            "is_compatible",
            "compatible_model_names",
            "variants",
            "upcoming_arrival",
        ]

    def get_in_stock(self, obj: Part) -> bool:
        return obj.stock > 0 and obj.availability == "in_stock"

    def get_discount_percent(self, obj: Part) -> int:
        if obj.mrp and obj.price and obj.mrp > obj.price:
            return int(round(float((obj.mrp - obj.price) / obj.mrp * Decimal("100"))))
        return 0

    def get_savings_amount(self, obj: Part) -> str:
        if obj.mrp and obj.price and obj.mrp > obj.price:
            return f"{(obj.mrp - obj.price).quantize(Decimal('0.01'))}"
        return "0.00"

    def get_margin_percent(self, obj: Part) -> float:
        if obj.price <= 0 or obj.cost_price <= 0:
            return 0.0
        return round(float((obj.price - obj.cost_price) / obj.price * Decimal("100")), 1)

    def get_stock_status(self, obj: Part) -> str:
        if obj.availability == "out_of_stock" or obj.stock == 0:
            if any(u.status == UpcomingStockStatus.PENDING for u in obj.upcoming_stocks.all()):
                return "arriving_soon"
            return "out_of_stock"
        if obj.is_low_stock:
            return "low_stock"
        return "in_stock"

    def get_stock_label(self, obj: Part) -> str:
        st = self.get_stock_status(obj)
        return {
            "in_stock": "In Stock",
            "low_stock": "Low Stock",
            "out_of_stock": "Out of Stock",
            "arriving_soon": "Arriving Soon",
        }[st]

    def get_compatible_model_names(self, obj: Part) -> list[str]:
        models_cached = list(obj.compatible_models.all())[:5]
        names = [f"{m.brand.name} {m.name}" for m in models_cached]
        if not names:
            variants_cached = list(obj.compatible_variants.all())[:5]
            names = [
                f"{v.model.brand.name} {v.model.name}"
                for v in variants_cached
            ]
        return names

    def to_representation(self, instance: Part) -> dict:
        data = super().to_representation(instance)
        request = self.context.get("request")
        user = getattr(request, "user", None)
        is_admin = bool(
            user and user.is_authenticated and (user.role in ("admin", "shopkeeper") or user.is_superuser)
        )
        is_internal = bool(
            is_admin or (user and user.is_authenticated and user.role == "staff")
        )
        if not is_internal:
            for hidden_key in (
                "shelf_no",
                "rack_no",
                "bin_no",
                "warehouse_notes",
                "cost_price",
                "purchase_price",
                "stock",
                "low_stock_threshold",
                "reorder_level",
                "supplier",
                "supplier_name",
                "last_purchased_at",
                "last_sold_at",
                "margin_percent",
                "sold_30d",
                "stock_value",
                "is_dead_stock",
            ):
                data.pop(hidden_key, None)
        elif not is_admin:
            for admin_key in (
                "cost_price",
                "purchase_price",
                "supplier",
                "supplier_name",
                "last_purchased_at",
                "last_sold_at",
                "margin_percent",
                "sold_30d",
                "stock_value",
                "is_dead_stock",
            ):
                data.pop(admin_key, None)
        return data

    def get_upcoming_arrival(self, obj: Part) -> dict | None:
        pending_list = [
            u for u in obj.upcoming_stocks.all() if u.status == UpcomingStockStatus.PENDING
        ]
        if not pending_list:
            return None
        pending = min(pending_list, key=lambda u: u.expected_date)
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
        model_id = self.context.get("model_id")
        if model_id:
            if any(m.id == model_id for m in obj.compatible_models.all()):
                return True
            return any(v.model_id == model_id for v in obj.compatible_variants.all())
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
    purchase_price = serializers.DecimalField(source="cost_price", max_digits=12, decimal_places=2, read_only=True)
    supplier_name = serializers.SerializerMethodField()
    margin_percent = serializers.SerializerMethodField()
    sold_30d = serializers.SerializerMethodField()
    stock_value = serializers.SerializerMethodField()
    is_dead_stock = serializers.SerializerMethodField()

    class Meta(PartListSerializer.Meta):
        fields = PartListSerializer.Meta.fields + [
            "description",
            "specs",
            "cost_price",
            "purchase_price",
            "margin_percent",
            "supplier",
            "supplier_name",
            "last_purchased_at",
            "last_sold_at",
            "sold_30d",
            "stock_value",
            "is_dead_stock",
            "images",
            "compatibilities",
            "reviews",
            "created_at",
            "updated_at",
        ]

    def get_supplier_name(self, obj: Part) -> str:
        return obj.supplier.name if obj.supplier else ""

    def get_margin_percent(self, obj: Part) -> float:
        if obj.price <= 0 or obj.cost_price <= 0:
            return 0.0
        return round(float((obj.price - obj.cost_price) / obj.price * Decimal("100")), 1)

    def get_sold_30d(self, obj: Part) -> int:
        annotated = getattr(obj, "sold_30d_annotated", None)
        if annotated is not None:
            return abs(int(annotated))
        since = timezone.now() - timedelta(days=30)
        total = (
            obj.stock_movements.filter(qty_change__lt=0, created_at__gte=since)
            .aggregate(total=Sum("qty_change"))
            .get("total")
            or 0
        )
        return abs(int(total))

    def get_stock_value(self, obj: Part) -> str:
        unit = obj.cost_price if obj.cost_price > 0 else obj.price
        return f"{(unit * obj.stock).quantize(Decimal('0.01'))}"

    def get_is_dead_stock(self, obj: Part) -> bool:
        if obj.stock == 0:
            return False
        cutoff = timezone.now() - timedelta(days=90)
        return bool(obj.last_sold_at and obj.last_sold_at < cutoff)


class LocationHistorySerializer(serializers.ModelSerializer):
    part_name = serializers.CharField(source="part.name", read_only=True)
    sku = serializers.CharField(source="part.sku", read_only=True)
    changed_by_name = serializers.CharField(source="changed_by.name", read_only=True)

    class Meta:
        model = LocationHistory
        fields = [
            "id",
            "part",
            "part_name",
            "sku",
            "old_shelf",
            "old_rack",
            "old_bin",
            "new_shelf",
            "new_rack",
            "new_bin",
            "changed_by_name",
            "note",
            "created_at",
        ]


class PartRequestSerializer(serializers.ModelSerializer):
    requested_by_name = serializers.CharField(source="requested_by.name", read_only=True)
    part_name = serializers.CharField(source="part.name", read_only=True)

    class Meta:
        model = PartRequest
        fields = [
            "id",
            "query_text",
            "part",
            "part_name",
            "requested_by_name",
            "customer_phone",
            "request_count",
            "note",
            "status",
            "created_at",
            "updated_at",
        ]


class AuditLogSerializer(serializers.ModelSerializer):
    actor_name = serializers.CharField(source="actor.name", read_only=True)

    class Meta:
        model = AuditLog
        fields = [
            "id",
            "actor_name",
            "action",
            "entity",
            "entity_id",
            "before",
            "after",
            "created_at",
        ]


class PartWriteSerializer(serializers.ModelSerializer):
    compatible_variant_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        write_only=True,
    )
    compatible_model_ids = serializers.ListField(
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
            "reorder_level",
            "warranty_months",
            "availability",
            "shelf_no",
            "rack_no",
            "bin_no",
            "warehouse_notes",
            "supplier",
            "is_featured",
            "is_active",
            "compatible_variant_ids",
            "compatible_model_ids",
        ]

    def validate(self, attrs: dict) -> dict:
        price = attrs.get("price", getattr(self.instance, "price", None))
        mrp = attrs.get("mrp", getattr(self.instance, "mrp", None))
        cost_price = attrs.get("cost_price", getattr(self.instance, "cost_price", None))
        if price is not None and price < Decimal("0.00"):
            raise serializers.ValidationError({"price": "Selling price cannot be negative."})
        if cost_price is not None and cost_price < Decimal("0.00"):
            raise serializers.ValidationError({"cost_price": "Buy rate cannot be negative."})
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
            "starts_at",
            "ends_at",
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
            "tamil_name",
            "tagline",
            "slogan",
            "tamil_slogan",
            "address",
            "tamil_address",
            "phone",
            "whatsapp",
            "email",
            "gstin",
            "hours",
            "maps_url",
            "stocked_brands",
            "delivery_policy",
            "return_window",
            "refund_timeline",
            "warranty_policy",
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
            "tamil_name",
            "tagline",
            "slogan",
            "tamil_slogan",
            "address",
            "tamil_address",
            "phone",
            "whatsapp",
            "email",
            "gstin",
            "hours",
            "maps_url",
            "stocked_brands",
            "delivery_policy",
            "return_window",
            "refund_timeline",
            "warranty_policy",
            "delivery_fee",
            "free_delivery_above",
            "logo_url",
            "social_links",
        ]


class ShopEnquirySerializer(serializers.ModelSerializer):
    class Meta:
        model = ShopEnquiry
        fields = [
            "id",
            "enquiry_type",
            "name",
            "phone",
            "message",
            "is_resolved",
            "created_at",
        ]
        read_only_fields = ["id", "is_resolved", "created_at"]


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
