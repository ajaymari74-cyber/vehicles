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


def _is_admin_request(context: dict) -> bool:
    request = context.get("request")
    user = getattr(request, "user", None)
    return bool(
        user
        and user.is_authenticated
        and (getattr(user, "role", None) in ("admin", "shopkeeper") or getattr(user, "is_superuser", False))
    )


class OrderItemSerializer(serializers.ModelSerializer):
    item_profit = serializers.SerializerMethodField()

    class Meta:
        model = OrderItem
        fields = [
            "id",
            "part",
            "part_name_snapshot",
            "sku_snapshot",
            "hsn_snapshot",
            "quantity",
            "cost_price_snapshot",
            "unit_price",
            "gst_rate",
            "tax_amount",
            "line_total",
            "item_profit",
        ]

    def get_item_profit(self, obj: OrderItem) -> str:
        profit = (obj.unit_price - obj.cost_price_snapshot) * obj.quantity
        return str(profit.quantize(Decimal("0.01")))

    def to_representation(self, instance: OrderItem) -> dict:
        data = super().to_representation(instance)
        if not _is_admin_request(self.context):
            data.pop("cost_price_snapshot", None)
            data.pop("item_profit", None)
        return data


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
    order_total_cost = serializers.SerializerMethodField()
    order_total_profit = serializers.SerializerMethodField()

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
            "order_total_cost",
            "order_total_profit",
            "payment_status",
            "notes",
            "items",
            "created_at",
            "updated_at",
        ]

    def get_order_total_cost(self, obj: Order) -> str:
        total = sum(
            (item.cost_price_snapshot * item.quantity for item in obj.items.all()),
            Decimal("0.00"),
        )
        return str(total.quantize(Decimal("0.01")))

    def get_order_total_profit(self, obj: Order) -> str:
        item_profit = sum(
            ((item.unit_price - item.cost_price_snapshot) * item.quantity for item in obj.items.all()),
            Decimal("0.00"),
        )
        net_profit = item_profit - (obj.discount_amount or Decimal("0.00"))
        return str(net_profit.quantize(Decimal("0.01")))

    def to_representation(self, instance: Order) -> dict:
        data = super().to_representation(instance)
        if not _is_admin_request(self.context):
            data.pop("order_total_cost", None)
            data.pop("order_total_profit", None)
        return data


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
