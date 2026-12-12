"""Billing, GST invoice generation, and Razorpay verification services."""
import base64
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import hmac
import json
import urllib.request
import uuid

from django.conf import settings
from django.db import transaction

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
    """Create a GST Invoice with sequential AJ-YYYY-NNNNNN number."""
    if hasattr(order, "invoice"):
        return order.invoice

    year = order.created_at.year if order.created_at else 2026
    invoice_number = f"AJ-{year}-{order.id:06d}"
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
            "delivery_fee": str(order.delivery_fee),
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


def create_razorpay_order_payload(order: Order) -> dict:
    """Create a Razorpay order via REST API when credentials exist, else return dummy mode payload."""
    key_id = getattr(settings, "RAZORPAY_KEY_ID", "").strip()
    key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "").strip()
    amount_paise = int((order.total_amount * 100).quantize(Decimal("1")))

    if key_id and key_secret:
        auth_bytes = base64.b64encode(f"{key_id}:{key_secret}".encode("utf-8")).decode("ascii")
        req = urllib.request.Request(
            "https://api.razorpay.com/v1/orders",
            data=json.dumps(
                {
                    "amount": amount_paise,
                    "currency": "INR",
                    "receipt": order.order_number,
                    "notes": {"order_id": order.id},
                }
            ).encode("utf-8"),
            headers={
                "Authorization": f"Basic {auth_bytes}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            rzp_data = json.loads(resp.read().decode("utf-8"))
        return {
            "provider": "razorpay",
            "key_id": key_id,
            "razorpay_order_id": rzp_data["id"],
            "amount_paise": amount_paise,
            "currency": "INR",
            "order_id": order.id,
            "order_number": order.order_number,
        }

    return {
        "provider": "dummy",
        "key_id": "",
        "razorpay_order_id": f"order_DUMMY_{uuid.uuid4().hex[:10].upper()}",
        "amount_paise": amount_paise,
        "currency": "INR",
        "order_id": order.id,
        "order_number": order.order_number,
    }


def verify_razorpay_signature(
    *,
    razorpay_order_id: str,
    razorpay_payment_id: str,
    razorpay_signature: str,
) -> bool:
    key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "").strip()
    if not key_secret:
        return True
    msg = f"{razorpay_order_id}|{razorpay_payment_id}".encode("utf-8")
    expected = hmac.new(key_secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, razorpay_signature or "")


def verify_webhook_signature(*, body_bytes: bytes, signature: str) -> bool:
    secret = getattr(settings, "RAZORPAY_WEBHOOK_SECRET", "").strip()
    if not secret:
        return True
    expected = hmac.new(secret.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature or "")


def finalize_verified_payment(
    *,
    order: Order,
    provider: str,
    method: str,
    transaction_id: str,
    raw_payload: dict | None = None,
) -> Invoice:
    """Idempotently record paid payment, update order status, ensure invoice & dispatch WhatsApp PDF."""
    from apps.billing.whatsapp import dispatch_invoice_whatsapp_async

    with transaction.atomic():
        locked = Order.objects.select_for_update().get(pk=order.pk)
        if not Payment.objects.filter(order=locked, transaction_id=transaction_id).exists():
            Payment.objects.create(
                order=locked,
                provider=provider,
                method=method,
                amount=locked.total_amount,
                status="paid",
                transaction_id=transaction_id,
                raw_payload=raw_payload or {},
            )
        if locked.payment_status != PaymentStatus.PAID:
            locked.payment_status = PaymentStatus.PAID
            locked.save(update_fields=["payment_status", "updated_at"])
        invoice = generate_invoice_for_order(locked)
        transaction.on_commit(lambda: dispatch_invoice_whatsapp_async(invoice.id))
    return invoice
