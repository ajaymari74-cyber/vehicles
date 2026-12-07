"""Atomic inventory services for stock updates and purchase order receiving."""
from decimal import Decimal
import uuid

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.catalog.models import Part
from apps.inventory.models import (
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseOrderStatus,
    StockMovement,
    StockMovementReason,
    Supplier,
)


def adjust_part_stock(
    *,
    part_id: int,
    qty_change: int,
    reason: str,
    reference_id: str = "",
    note: str = "",
    actor=None,
) -> tuple[Part, StockMovement]:
    """Atomically lock part row, update stock, and record StockMovement ledger."""
    if qty_change == 0:
        raise ValidationError({"qty_change": "Quantity change cannot be zero."})

    with transaction.atomic():
        part = Part.objects.select_for_update().get(pk=part_id)
        new_stock = part.stock + qty_change
        if new_stock < 0:
            raise ValidationError(
                {
                    "stock": (
                        f"Insufficient stock for '{part.name}' "
                        f"(available: {part.stock}, requested change: {qty_change})."
                    )
                }
            )
        before = part.stock
        part.stock = new_stock
        part.save(update_fields=["stock", "updated_at"])

        movement = StockMovement.objects.create(
            part=part,
            qty_change=qty_change,
            stock_before=before,
            stock_after=new_stock,
            reason=reason,
            reference_id=reference_id,
            note=note,
            actor=actor,
        )

        # Broadcast after DB commit when realtime module is wired
        transaction.on_commit(
            lambda: _notify_stock_change(part_id=part.id, movement_id=movement.id)
        )

    return part, movement


def _notify_stock_change(*, part_id: int, movement_id: int) -> None:
    try:
        from apps.realtime.services import broadcast_stock_change

        broadcast_stock_change(part_id=part_id)
    except Exception:
        pass


def create_purchase_order(
    *,
    supplier: Supplier,
    items_data: list[dict],
    notes: str = "",
    status: str = PurchaseOrderStatus.ORDERED,
    actor=None,
) -> PurchaseOrder:
    """Create a PurchaseOrder and its items inside a transaction."""
    if not items_data:
        raise ValidationError({"items": "At least one item is required."})

    with transaction.atomic():
        po_number = f"PO-{timezone.now():%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"
        po = PurchaseOrder.objects.create(
            po_number=po_number,
            supplier=supplier,
            status=status,
            notes=notes,
            created_by=actor,
        )
        total = Decimal("0.00")
        po_items = []
        for item in items_data:
            part = item["part"]
            qty = item["quantity"]
            unit_cost = item["unit_cost"]
            total += unit_cost * qty
            po_items.append(
                PurchaseOrderItem(
                    purchase_order=po,
                    part=part,
                    quantity=qty,
                    unit_cost=unit_cost,
                )
            )
        PurchaseOrderItem.objects.bulk_create(po_items)
        po.total_amount = total
        po.save(update_fields=["total_amount"])
    return po


def receive_purchase_order(*, po: PurchaseOrder, actor=None) -> PurchaseOrder:
    """Receive all PO items into stock atomically and mark PO as received."""
    with transaction.atomic():
        locked_po = PurchaseOrder.objects.select_for_update().get(pk=po.pk)
        if locked_po.status == PurchaseOrderStatus.RECEIVED:
            raise ValidationError({"status": "Purchase order has already been received."})
        if locked_po.status == PurchaseOrderStatus.CANCELLED:
            raise ValidationError({"status": "Cancelled purchase order cannot be received."})

        for item in locked_po.items.select_related("part").all():
            adjust_part_stock(
                part_id=item.part_id,
                qty_change=item.quantity,
                reason=StockMovementReason.PURCHASE,
                reference_id=locked_po.po_number,
                note=f"Received from {locked_po.supplier.name}",
                actor=actor,
            )

        locked_po.status = PurchaseOrderStatus.RECEIVED
        locked_po.received_at = timezone.now()
        locked_po.save(update_fields=["status", "received_at"])

    return locked_po
