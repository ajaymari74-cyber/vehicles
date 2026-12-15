"""Inventory models: Supplier, PurchaseOrder, PurchaseOrderItem, and StockMovement ledger."""
from decimal import Decimal

from django.conf import settings
from django.db import models

from apps.catalog.models import Part


class Supplier(models.Model):
    name = models.CharField(max_length=140)
    contact_person = models.CharField(max_length=120, blank=True, default="")
    phone = models.CharField(max_length=20)
    email = models.EmailField(blank=True, default="")
    gstin = models.CharField(max_length=15, blank=True, default="")
    address = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class PurchaseOrderStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    ORDERED = "ordered", "Ordered"
    RECEIVED = "received", "Received"
    CANCELLED = "cancelled", "Cancelled"


class PurchaseOrder(models.Model):
    po_number = models.CharField(max_length=32, unique=True, db_index=True)
    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.PROTECT,
        related_name="purchase_orders",
    )
    status = models.CharField(
        max_length=20,
        choices=PurchaseOrderStatus.choices,
        default=PurchaseOrderStatus.ORDERED,
    )
    total_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    notes = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="created_purchase_orders",
    )
    received_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.po_number} ({self.supplier.name})"


class PurchaseOrderItem(models.Model):
    purchase_order = models.ForeignKey(
        PurchaseOrder,
        on_delete=models.CASCADE,
        related_name="items",
    )
    part = models.ForeignKey(
        Part,
        on_delete=models.PROTECT,
        related_name="purchase_order_items",
    )
    quantity = models.PositiveIntegerField()
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2)

    @property
    def line_total(self) -> Decimal:
        return self.unit_cost * self.quantity


class StockMovementReason(models.TextChoices):
    SALE = "sale", "Online Sale"
    POS_SALE = "pos_sale", "POS Sale"
    PURCHASE = "purchase", "Purchase Received"
    ADJUSTMENT = "adjustment", "Manual Adjustment"
    STOCKTAKE = "stocktake", "Physical Stocktake"
    DAMAGE = "damage", "Damage / Write-off"
    RETURN = "return", "Customer Return"
    CANCELLATION = "cancellation", "Order Cancellation"


class StockMovement(models.Model):
    part = models.ForeignKey(
        Part,
        on_delete=models.CASCADE,
        related_name="stock_movements",
    )
    qty_change = models.IntegerField()
    stock_before = models.PositiveIntegerField()
    stock_after = models.PositiveIntegerField()
    reason = models.CharField(
        max_length=20,
        choices=StockMovementReason.choices,
        db_index=True,
    )
    reference_id = models.CharField(max_length=64, blank=True, default="")
    note = models.CharField(max_length=255, blank=True, default="")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        sign = "+" if self.qty_change >= 0 else ""
        return f"{self.part.sku}: {sign}{self.qty_change} ({self.reason})"
