"""Atomic services for garage, cart, checkout, POS billing, order status, and returns."""
from decimal import Decimal
import uuid

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts.models import Address, CustomerProfile, User
from apps.billing.services import (
    compute_item_gst,
    generate_invoice_for_order,
    quantize_money,
    record_payment_for_order,
    split_gst_taxes,
)
from apps.billing.whatsapp import dispatch_invoice_whatsapp_async
from apps.catalog.models import Coupon, CouponType, Part, ShopSettings
from apps.inventory.models import StockMovement, StockMovementReason
from apps.orders.models import (
    Cart,
    CartItem,
    FulfillmentType,
    GarageVehicle,
    Order,
    OrderItem,
    OrderSource,
    OrderStatus,
    PaymentStatus,
)

VALID_ORDER_TRANSITIONS: dict[str, set[str]] = {
    OrderStatus.PLACED: {OrderStatus.CONFIRMED, OrderStatus.CANCELLED},
    OrderStatus.CONFIRMED: {OrderStatus.PACKED, OrderStatus.CANCELLED},
    OrderStatus.PACKED: {OrderStatus.SHIPPED, OrderStatus.READY, OrderStatus.CANCELLED},
    OrderStatus.SHIPPED: {OrderStatus.DELIVERED, OrderStatus.CANCELLED},
    OrderStatus.READY: {OrderStatus.DELIVERED, OrderStatus.CANCELLED},
    OrderStatus.DELIVERED: {OrderStatus.RETURNED},
    OrderStatus.CANCELLED: set(),
    OrderStatus.RETURNED: set(),
}


def set_primary_garage_vehicle(*, user: User, garage_vehicle: GarageVehicle) -> GarageVehicle:
    with transaction.atomic():
        GarageVehicle.objects.filter(user=user, is_primary=True).update(is_primary=False)
        garage_vehicle.is_primary = True
        garage_vehicle.save(update_fields=["is_primary"])
    return garage_vehicle


def _load_prefetched_cart(cart_id: int) -> Cart:
    return (
        Cart.objects.prefetch_related(
            "items__part__category",
            "items__part__images",
            "items__part__variants",
            "items__part__upcoming_stocks",
            "items__part__compatible_models__brand",
            "items__part__compatible_variants__model__brand",
        )
        .get(pk=cart_id)
    )


def get_or_create_cart(user: User) -> Cart:
    cart, _ = Cart.objects.get_or_create(user=user)
    return _load_prefetched_cart(cart.id)


def add_or_update_cart_item(*, user: User, part_id: int, quantity: int) -> Cart:
    if quantity < 1:
        raise ValidationError({"quantity": "Quantity must be at least 1."})
    part = Part.objects.filter(pk=part_id, is_active=True).first()
    if part is None:
        raise ValidationError({"part": "Part not found or inactive."})
    if part.stock < quantity:
        raise ValidationError({"quantity": f"Only {part.stock} units available in stock."})

    cart, _ = Cart.objects.get_or_create(user=user)
    item, created = CartItem.objects.get_or_create(
        cart=cart,
        part=part,
        defaults={"quantity": quantity},
    )
    if not created:
        item.quantity = quantity
        item.save(update_fields=["quantity"])
    return _load_prefetched_cart(cart.id)


def validate_coupon_for_amount(*, code: str, gross_amount: Decimal) -> tuple[Coupon, Decimal]:
    """Validate coupon eligibility and compute discount amount server-side."""
    cleaned = (code or "").strip().upper()
    if not cleaned:
        raise ValidationError({"code": "Coupon code is required."})
    coupon = Coupon.objects.filter(code__iexact=cleaned, is_active=True).first()
    if coupon is None:
        raise ValidationError({"code": "Invalid or inactive coupon code."})
    if coupon.expires_at and coupon.expires_at < timezone.now():
        raise ValidationError({"code": "This coupon has expired."})
    if coupon.used_count >= coupon.usage_limit:
        raise ValidationError({"code": "Coupon usage limit has been reached."})
    if gross_amount < coupon.min_amount:
        raise ValidationError(
            {"code": f"Minimum order of Rs.{coupon.min_amount} required for {coupon.code}."}
        )
    if coupon.discount_type == CouponType.PERCENT:
        raw_disc = (gross_amount * coupon.value) / Decimal("100.00")
        disc = min(quantize_money(raw_disc), coupon.max_discount)
    else:
        disc = min(quantize_money(coupon.value), coupon.max_discount)
    return coupon, min(disc, gross_amount)


def compute_delivery_fee(*, fulfillment_type: str, gross_amount: Decimal) -> Decimal:
    if fulfillment_type != FulfillmentType.DELIVERY:
        return Decimal("0.00")
    shop = ShopSettings.objects.first()
    if shop is None:
        return Decimal("0.00") if gross_amount >= Decimal("999.00") else Decimal("49.00")
    if gross_amount >= shop.free_delivery_above:
        return Decimal("0.00")
    return quantize_money(shop.delivery_fee)


def _create_order_from_lines(
    *,
    lines: list[tuple[int, int]],  # (part_id, quantity)
    source: str,
    customer: User | None,
    customer_name: str,
    customer_phone: str,
    customer_state_code: str,
    address_snapshot: dict,
    fulfillment_type: str,
    discount_amount: Decimal,
    delivery_fee: Decimal = Decimal("0.00"),
    coupon_code: str = "",
    whatsapp_number: str = "",
    payment_method: str,
    idempotency_key: str | None,
    notes: str,
    created_by: User | None,
) -> Order:
    if not lines:
        raise ValidationError({"items": "Cannot create an order with zero items."})

    # Merge duplicate part_ids & sort by PK to prevent deadlocks under concurrent checkouts
    merged: dict[int, int] = {}
    for part_id, qty in lines:
        if qty < 1:
            raise ValidationError({"quantity": "Quantity must be at least 1."})
        merged[part_id] = merged.get(part_id, 0) + qty

    sorted_ids = sorted(merged.keys())
    movement_reason = (
        StockMovementReason.POS_SALE
        if source == OrderSource.POS
        else StockMovementReason.SALE
    )

    with transaction.atomic():
        if idempotency_key:
            existing = Order.objects.filter(idempotency_key=idempotency_key).first()
            if existing is not None:
                return existing

        locked_parts = {
            p.id: p
            for p in Part.objects.select_for_update().filter(id__in=sorted_ids)
        }
        if len(locked_parts) != len(sorted_ids):
            raise ValidationError({"items": "One or more selected parts do not exist."})

        subtotal = Decimal("0.00")
        total_tax = Decimal("0.00")
        gross_total = Decimal("0.00")
        prepared_items: list[dict] = []

        for pid in sorted_ids:
            part = locked_parts[pid]
            qty = merged[pid]
            if not part.is_active:
                raise ValidationError({"items": f"'{part.name}' is currently inactive."})
            if part.stock < qty:
                raise ValidationError(
                    {
                        "stock": (
                            f"Insufficient stock for '{part.name}': "
                            f"available {part.stock}, requested {qty}."
                        )
                    }
                )

            taxable, tax_amt, line_total = compute_item_gst(
                unit_price=part.price,
                quantity=qty,
                gst_rate=part.gst_rate,
            )
            subtotal += taxable
            total_tax += tax_amt
            gross_total += line_total
            prepared_items.append(
                {
                    "part": part,
                    "qty": qty,
                    "tax_amt": tax_amt,
                    "line_total": line_total,
                }
            )

        discount = quantize_money(max(Decimal("0.00"), min(discount_amount, gross_total)))
        net_total = quantize_money(gross_total - discount + delivery_fee)
        cgst, sgst, igst = split_gst_taxes(
            total_tax=total_tax,
            customer_state_code=customer_state_code,
        )

        order_number = f"ORD-{timezone.now():%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"
        initial_status = (
            OrderStatus.DELIVERED if source == OrderSource.POS else OrderStatus.PLACED
        )
        order = Order.objects.create(
            order_number=order_number,
            source=source,
            customer=customer,
            customer_name=customer_name,
            customer_phone=customer_phone,
            whatsapp_number=whatsapp_number or customer_phone,
            customer_state_code=customer_state_code,
            address_snapshot=address_snapshot,
            fulfillment_type=fulfillment_type,
            status=initial_status,
            subtotal=subtotal,
            discount_amount=discount,
            delivery_fee=delivery_fee,
            coupon_code=coupon_code,
            cgst_amount=cgst,
            sgst_amount=sgst,
            igst_amount=igst,
            total_amount=net_total,
            idempotency_key=idempotency_key,
            notes=notes,
            created_by=created_by,
        )

        changed_part_ids: list[int] = []
        for entry in prepared_items:
            part: Part = entry["part"]
            qty: int = entry["qty"]
            before = part.stock
            after = before - qty
            part.stock = after
            part.save(update_fields=["stock", "updated_at"])
            changed_part_ids.append(part.id)

            StockMovement.objects.create(
                part=part,
                qty_change=-qty,
                stock_before=before,
                stock_after=after,
                reason=movement_reason,
                reference_id=order.order_number,
                note=f"{source.upper()} order {order.order_number}",
                actor=created_by,
            )

            OrderItem.objects.create(
                order=order,
                part=part,
                part_name_snapshot=part.name,
                sku_snapshot=part.sku,
                hsn_snapshot=part.hsn_code,
                quantity=qty,
                cost_price_snapshot=part.cost_price,
                unit_price=part.price,
                gst_rate=part.gst_rate,
                tax_amount=entry["tax_amt"],
                line_total=entry["line_total"],
            )

        record_payment_for_order(order=order, method=payment_method)
        invoice = generate_invoice_for_order(order)

        if customer is not None:
            profile, _ = CustomerProfile.objects.get_or_create(user=customer)
            CustomerProfile.objects.filter(pk=profile.pk).update(
                total_orders=F("total_orders") + 1,
                total_spent=F("total_spent") + net_total,
            )

        transaction.on_commit(
            lambda: (
                _broadcast_order_and_stock(
                    order_id=order.id,
                    part_ids=changed_part_ids,
                ),
                dispatch_invoice_whatsapp_async(invoice.id),
            )
        )

    return order


def checkout_from_cart(
    *,
    user: User,
    address_id: int | None,
    fulfillment_type: str,
    payment_method: str = "upi",
    coupon_code: str = "",
    whatsapp_number: str = "",
    notes: str = "",
) -> Order:
    """Atomically convert user's cart into a paid Order + Invoice."""
    with transaction.atomic():
        cart = get_or_create_cart(user)
        cart_items = list(cart.items.select_related("part").all())
        if not cart_items:
            raise ValidationError({"cart": "Your cart is empty."})

        address_snapshot: dict = {}
        if fulfillment_type == FulfillmentType.DELIVERY:
            if address_id:
                addr = Address.objects.filter(pk=address_id, user=user).first()
            else:
                addr = Address.objects.filter(user=user, is_default=True).first()
            if addr is None:
                raise ValidationError({"address_id": "A delivery address is required."})
            address_snapshot = {
                "label": addr.label,
                "recipient_name": addr.recipient_name,
                "phone": addr.phone,
                "line1": addr.line1,
                "line2": addr.line2,
                "city": addr.city,
                "state": addr.state,
                "pincode": addr.pincode,
            }

        gross_total = sum(
            (ci.part.price * ci.quantity for ci in cart_items),
            Decimal("0.00"),
        )
        discount_amount = Decimal("0.00")
        applied_code = ""
        if coupon_code.strip():
            coupon, discount_amount = validate_coupon_for_amount(
                code=coupon_code,
                gross_amount=gross_total,
            )
            applied_code = coupon.code
            Coupon.objects.filter(pk=coupon.pk).update(used_count=F("used_count") + 1)

        delivery_fee = compute_delivery_fee(
            fulfillment_type=fulfillment_type,
            gross_amount=gross_total,
        )
        resolved_wa = (whatsapp_number or user.whatsapp_number or user.phone).strip()

        lines = [(ci.part_id, ci.quantity) for ci in cart_items]
        order = _create_order_from_lines(
            lines=lines,
            source=OrderSource.APP,
            customer=user,
            customer_name=user.name or user.phone,
            customer_phone=user.phone,
            customer_state_code="33",
            address_snapshot=address_snapshot,
            fulfillment_type=fulfillment_type,
            discount_amount=discount_amount,
            delivery_fee=delivery_fee,
            coupon_code=applied_code,
            whatsapp_number=resolved_wa,
            payment_method=payment_method,
            idempotency_key=None,
            notes=notes,
            created_by=user,
        )
        cart.items.all().delete()
    return order


def reorder_to_cart(*, user: User, order: Order) -> Cart:
    """Copy all in-stock items from a previous order back into the customer's cart."""
    with transaction.atomic():
        cart = get_or_create_cart(user)
        for oi in order.items.select_related("part").all():
            if oi.part and oi.part.is_active and oi.part.stock > 0:
                target_qty = min(oi.quantity, oi.part.stock)
                item, created = CartItem.objects.get_or_create(
                    cart=cart,
                    part=oi.part,
                    defaults={"quantity": target_qty},
                )
                if not created:
                    item.quantity = min(item.quantity + target_qty, oi.part.stock)
                    item.save(update_fields=["quantity"])
        return get_or_create_cart(user)


def create_pos_bill(
    *,
    staff_user: User,
    items: list[dict],
    customer_phone: str = "",
    customer_name: str = "Walk-in Customer",
    discount_amount: Decimal = Decimal("0.00"),
    payment_method: str = "cash",
    idempotency_key: str | None = None,
    notes: str = "",
) -> Order:
    """Create an immediate POS counter bill with optional customer lookup and idempotency."""
    customer = None
    cleaned_phone = customer_phone.strip()
    if cleaned_phone:
        customer = User.objects.filter(phone=cleaned_phone).first()
        if customer and (not customer_name or customer_name == "Walk-in Customer"):
            customer_name = customer.name or customer.phone

    lines = [(entry["part_id"], entry["quantity"]) for entry in items]
    return _create_order_from_lines(
        lines=lines,
        source=OrderSource.POS,
        customer=customer,
        customer_name=customer_name or "Walk-in Customer",
        customer_phone=cleaned_phone,
        customer_state_code="33",
        address_snapshot={},
        fulfillment_type=FulfillmentType.COUNTER,
        discount_amount=discount_amount,
        payment_method=payment_method,
        idempotency_key=idempotency_key or None,
        notes=notes,
        created_by=staff_user,
    )


def _restore_order_stock(*, order: Order, reason: str, actor: User | None) -> list[int]:
    changed_part_ids: list[int] = []
    order_items = list(order.items.order_by("part_id").all())
    part_ids = [oi.part_id for oi in order_items]
    locked_parts = {
        p.id: p for p in Part.objects.select_for_update().filter(id__in=part_ids)
    }
    for oi in order_items:
        part = locked_parts[oi.part_id]
        before = part.stock
        after = before + oi.quantity
        part.stock = after
        part.save(update_fields=["stock", "updated_at"])
        changed_part_ids.append(part.id)
        StockMovement.objects.create(
            part=part,
            qty_change=oi.quantity,
            stock_before=before,
            stock_after=after,
            reason=reason,
            reference_id=order.order_number,
            note=f"Restored due to {reason} on {order.order_number}",
            actor=actor,
        )
    return changed_part_ids


def update_order_status(*, order: Order, new_status: str, actor: User) -> Order:
    """Transition order status; cancelling restores stock atomically."""
    with transaction.atomic():
        locked = Order.objects.select_for_update().get(pk=order.pk)
        if locked.status == new_status:
            return locked

        allowed = VALID_ORDER_TRANSITIONS.get(locked.status, set())
        if new_status not in allowed:
            raise ValidationError(
                {
                    "status": (
                        f"Cannot transition order from '{locked.status}' to '{new_status}'."
                    )
                }
            )

        changed_part_ids: list[int] = []
        if new_status == OrderStatus.CANCELLED:
            changed_part_ids = _restore_order_stock(
                order=locked,
                reason=StockMovementReason.CANCELLATION,
                actor=actor,
            )
            if locked.payment_status == PaymentStatus.PAID:
                locked.payment_status = PaymentStatus.REFUNDED
        elif new_status == OrderStatus.RETURNED:
            changed_part_ids = _restore_order_stock(
                order=locked,
                reason=StockMovementReason.RETURN,
                actor=actor,
            )
            if locked.payment_status == PaymentStatus.PAID:
                locked.payment_status = PaymentStatus.REFUNDED

        locked.status = new_status
        locked.save(update_fields=["status", "payment_status", "updated_at"])

        transaction.on_commit(
            lambda: _broadcast_status_change(
                order_id=locked.id,
                part_ids=changed_part_ids,
            )
        )

    return locked


def _broadcast_order_and_stock(*, order_id: int, part_ids: list[int]) -> None:
    try:
        from apps.realtime.services import broadcast_order_created, broadcast_stock_change

        broadcast_order_created(order_id=order_id)
        for pid in part_ids:
            broadcast_stock_change(part_id=pid)
    except Exception:
        pass


def _broadcast_status_change(*, order_id: int, part_ids: list[int]) -> None:
    try:
        from apps.realtime.services import (
            broadcast_order_status_changed,
            broadcast_stock_change,
        )

        broadcast_order_status_changed(order_id=order_id)
        for pid in part_ids:
            broadcast_stock_change(part_id=pid)
    except Exception:
        pass
