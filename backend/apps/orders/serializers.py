"""Serializers for Garage, Wishlist, Cart, Orders, Checkout, and POS."""
from decimal import Decimal

from rest_framework import serializers

from apps.catalog.serializers import PartListSerializer, VehicleVariantSerializer
from apps.orders.models import (
    Cart,
    CartItem,
    FulfillmentType,
    GarageVehicle,
    Order,
    OrderItem,
    OrderStatus,
    WishlistItem,
)


class GarageVehicleSerializer(serializers.ModelSerializer):
    variant_detail = VehicleVariantSerializer(source="variant", read_only=True)

    class Meta:
        model = GarageVehicle
        fields = [
            "id",
            "variant",
            "variant_detail",
            "nickname",
            "registration_no",
            "is_primary",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class WishlistItemSerializer(serializers.ModelSerializer):
    part_detail = PartListSerializer(source="part", read_only=True)

    class Meta:
        model = WishlistItem
        fields = ["id", "part", "part_detail", "created_at"]
        read_only_fields = ["id", "created_at"]


class CartItemSerializer(serializers.ModelSerializer):
    part_detail = PartListSerializer(source="part", read_only=True)
    line_total = serializers.SerializerMethodField()

    class Meta:
        model = CartItem
        fields = ["id", "part", "part_detail", "quantity", "line_total"]

    def get_line_total(self, obj: CartItem) -> str:
        return str(obj.part.price * obj.quantity)


class CartSerializer(serializers.ModelSerializer):
    items = CartItemSerializer(many=True, read_only=True)
    total_amount = serializers.SerializerMethodField()
    item_count = serializers.SerializerMethodField()

    class Meta:
        model = Cart
        fields = ["id", "items", "item_count", "total_amount", "updated_at"]

    def get_total_amount(self, obj: Cart) -> str:
        total = sum((item.part.price * item.quantity for item in obj.items.all()), Decimal("0.00"))
        return str(total)

    def get_item_count(self, obj: Cart) -> int:
        return sum(item.quantity for item in obj.items.all())


class CartAddSerializer(serializers.Serializer):
    part_id = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=1, default=1)


class OrderItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderItem
        fields = [
            "id",
            "part",
            "part_name_snapshot",
            "sku_snapshot",
            "hsn_snapshot",
            "quantity",
            "unit_price",
            "gst_rate",
            "tax_amount",
            "line_total",
        ]


class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)
    invoice_number = serializers.CharField(
        source="invoice.invoice_number",
        read_only=True,
        default="",
    )
    whatsapp_status = serializers.CharField(
        source="invoice.whatsapp_status",
        read_only=True,
        default="pending",
    )

    class Meta:
        model = Order
        fields = [
            "id",
            "order_number",
            "invoice_number",
            "whatsapp_status",
            "whatsapp_number",
            "source",
            "customer",
            "customer_name",
            "customer_phone",
            "address_snapshot",
            "fulfillment_type",
            "status",
            "subtotal",
            "discount_amount",
            "delivery_fee",
            "coupon_code",
            "cgst_amount",
            "sgst_amount",
            "igst_amount",
            "total_amount",
            "payment_status",
            "notes",
            "items",
            "created_at",
            "updated_at",
        ]


class CheckoutSerializer(serializers.Serializer):
    address_id = serializers.IntegerField(required=False, allow_null=True)
    fulfillment_type = serializers.ChoiceField(
        choices=[FulfillmentType.DELIVERY, FulfillmentType.PICKUP],
        default=FulfillmentType.DELIVERY,
    )
    payment_method = serializers.ChoiceField(
        choices=["upi", "card", "cod", "netbanking"],
        default="upi",
    )
    coupon_code = serializers.CharField(required=False, allow_blank=True, default="")
    whatsapp_number = serializers.CharField(required=False, allow_blank=True, default="")
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class CouponValidateSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=32)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.00"))


class POSItemInputSerializer(serializers.Serializer):
    part_id = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=1)


class POSBillSerializer(serializers.Serializer):
    items = POSItemInputSerializer(many=True)
    customer_phone = serializers.CharField(required=False, allow_blank=True, default="")
    customer_name = serializers.CharField(required=False, allow_blank=True, default="Walk-in Customer")
    discount_amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        default=Decimal("0.00"),
        min_value=Decimal("0.00"),
    )
    payment_method = serializers.ChoiceField(
        choices=["cash", "upi", "card"],
        default="cash",
    )
    idempotency_key = serializers.CharField(required=False, allow_blank=True, default="")
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class OrderStatusUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=OrderStatus.choices)
