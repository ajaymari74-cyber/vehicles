"""Billing & GST calculation services."""
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings

from apps.billing.models import Invoice, Payment
from apps.billing.providers import get_payment_provider
from apps.orders.models import Order, PaymentStatus


def quantize_money(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def compute_item_gst(
    *,
    unit_price: Decimal,
    quantity: int,
    gst_rate: Decimal,
) -> tuple[Decimal, Decimal, Decimal]:
    """Treat unit_price as GST-inclusive retail price; return (taxable_line, tax_amount, line_total)."""
    line_total = quantize_money(unit_price * quantity)
    divisor = Decimal("1.00") + (gst_rate / Decimal("100.00"))
    taxable = quantize_money(line_total / divisor)
    tax_amount = line_total - taxable
    return taxable, tax_amount, line_total


def split_gst_taxes(
    *,
    total_tax: Decimal,
    customer_state_code: str,
) -> tuple[Decimal, Decimal, Decimal]:
    """Return (cgst, sgst, igst) based on intra-state vs inter-state."""
    shop_state = getattr(settings, "SHOP_STATE_CODE", "33")
    if customer_state_code == shop_state or not customer_state_code:
        half = quantize_money(total_tax / Decimal("2.00"))
        return half, total_tax - half, Decimal("0.00")
    return Decimal("0.00"), Decimal("0.00"), total_tax


def generate_invoice_for_order(order: Order) -> Invoice:
    """Create a GST Invoice with sequential MS-YYYY-NNNNNN number."""
    if hasattr(order, "invoice"):
        return order.invoice

    year = order.created_at.year if order.created_at else 2026
    invoice_number = f"MS-{year}-{order.id:06d}"
    items_breakup = [
        {
            "sku": item.sku_snapshot,
            "hsn": item.hsn_snapshot,
            "qty": item.quantity,
            "gst_rate": str(item.gst_rate),
            "tax_amount": str(item.tax_amount),
            "line_total": str(item.line_total),
        }
        for item in order.items.all()
    ]
    return Invoice.objects.create(
        order=order,
        invoice_number=invoice_number,
        gst_breakup={
            "subtotal": str(order.subtotal),
            "cgst": str(order.cgst_amount),
            "sgst": str(order.sgst_amount),
            "igst": str(order.igst_amount),
            "discount": str(order.discount_amount),
            "total": str(order.total_amount),
            "items": items_breakup,
        },
    )


def record_payment_for_order(
    *,
    order: Order,
    provider_name: str = "dummy",
    method: str = "upi",
) -> Payment:
    provider = get_payment_provider(provider_name)
    result = provider.charge(
        amount=order.total_amount,
        method=method,
        reference=order.order_number,
    )
    payment = Payment.objects.create(
        order=order,
        provider=result.provider,
        method=result.method,
        amount=order.total_amount,
        status="paid" if result.success else "failed",
        transaction_id=result.transaction_id,
        raw_payload=result.raw_payload,
    )
    if result.success:
        order.payment_status = PaymentStatus.PAID
        order.save(update_fields=["payment_status", "updated_at"])
    return payment
