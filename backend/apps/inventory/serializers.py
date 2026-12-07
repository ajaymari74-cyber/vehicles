"""Inventory serializers."""
from rest_framework import serializers

from apps.catalog.models import Part
from apps.inventory.models import (
    PurchaseOrder,
    PurchaseOrderItem,
    StockMovement,
    StockMovementReason,
    Supplier,
)


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = [
            "id",
            "name",
            "contact_person",
            "phone",
            "email",
            "gstin",
            "address",
            "is_active",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class StockMovementSerializer(serializers.ModelSerializer):
    part_name = serializers.CharField(source="part.name", read_only=True)
    part_sku = serializers.CharField(source="part.sku", read_only=True)
    actor_name = serializers.CharField(source="actor.name", read_only=True, default="")

    class Meta:
        model = StockMovement
        fields = [
            "id",
            "part",
            "part_name",
            "part_sku",
            "qty_change",
            "stock_before",
            "stock_after",
            "reason",
            "reference_id",
            "note",
            "actor_name",
            "created_at",
        ]


class StockAdjustSerializer(serializers.Serializer):
    qty_change = serializers.IntegerField()
    reason = serializers.ChoiceField(
        choices=[
            StockMovementReason.ADJUSTMENT,
            StockMovementReason.PURCHASE,
            StockMovementReason.RETURN,
        ],
        default=StockMovementReason.ADJUSTMENT,
    )
    note = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class PurchaseOrderItemWriteSerializer(serializers.Serializer):
    part = serializers.PrimaryKeyRelatedField(queryset=Part.objects.all())
    quantity = serializers.IntegerField(min_value=1)
    unit_cost = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0)


class PurchaseOrderItemReadSerializer(serializers.ModelSerializer):
    part_name = serializers.CharField(source="part.name", read_only=True)
    part_sku = serializers.CharField(source="part.sku", read_only=True)
    line_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = PurchaseOrderItem
        fields = ["id", "part", "part_name", "part_sku", "quantity", "unit_cost", "line_total"]


class PurchaseOrderReadSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    items = PurchaseOrderItemReadSerializer(many=True, read_only=True)

    class Meta:
        model = PurchaseOrder
        fields = [
            "id",
            "po_number",
            "supplier",
            "supplier_name",
            "status",
            "total_amount",
            "notes",
            "items",
            "received_at",
            "created_at",
        ]


class PurchaseOrderCreateSerializer(serializers.Serializer):
    supplier = serializers.PrimaryKeyRelatedField(queryset=Supplier.objects.all())
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    items = PurchaseOrderItemWriteSerializer(many=True)
