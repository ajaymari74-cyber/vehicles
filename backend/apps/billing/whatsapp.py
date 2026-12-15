"""WhatsApp Business Cloud API invoice PDF dispatcher with 3x retry."""
import json
import logging
import threading
import time
import urllib.error
import urllib.request

from django.conf import settings
from django.core.files.base import ContentFile
from django.utils import timezone

from apps.billing.models import Invoice, WhatsappDeliveryStatus
from apps.billing.pdf import generate_invoice_pdf_bytes

logger = logging.getLogger(__name__)


def _sanitize_phone(phone: str) -> str:
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if len(digits) == 10:
        return f"91{digits}"
    return digits


def ensure_invoice_pdf_saved(invoice: Invoice) -> bytes:
    """Generate and persist the GST invoice PDF file if not already saved."""
    pdf_bytes = generate_invoice_pdf_bytes(invoice)
    if not invoice.pdf_file:
        invoice.pdf_file.save(
            f"{invoice.invoice_number}.pdf",
            ContentFile(pdf_bytes),
            save=True,
        )
    return pdf_bytes


def send_invoice_whatsapp(invoice: Invoice, *, max_retries: int = 3) -> bool:
    """Send generated GST PDF invoice to customer's WhatsApp via Cloud API."""
    ensure_invoice_pdf_saved(invoice)
    order = invoice.order
    to_phone = _sanitize_phone(order.whatsapp_number or order.customer_phone)
    token = getattr(settings, "WHATSAPP_TOKEN", "").strip()
    phone_id = getattr(settings, "WHATSAPP_PHONE_ID", "").strip()

    if not to_phone:
        invoice.whatsapp_status = WhatsappDeliveryStatus.FAILED
        invoice.last_error = "No WhatsApp number found on customer order."
        invoice.save(update_fields=["whatsapp_status", "last_error"])
        return False

    if not token or not phone_id:
        invoice.whatsapp_status = WhatsappDeliveryStatus.FAILED
        invoice.last_error = (
            "WhatsApp Cloud API credentials not configured — use Resend or Share PDF."
        )
        invoice.save(update_fields=["whatsapp_status", "last_error"])
        return False

    pdf_url = ""
    if invoice.pdf_file:
        try:
            pdf_url = invoice.pdf_file.url
        except Exception:
            pdf_url = ""

    payload = {
        "messaging_product": "whatsapp",
        "to": to_phone,
        "type": "document" if pdf_url.startswith("http") else "text",
    }
    if pdf_url.startswith("http"):
        payload["document"] = {
            "link": pdf_url,
            "filename": f"{invoice.invoice_number}.pdf",
            "caption": (
                f"Aruljothi Auto Spares Tax Invoice {invoice.invoice_number} "
                f"for Order {order.order_number} (Rs.{order.total_amount}). "
                "Ride Safe... Ride Better..."
            ),
        }
    else:
        payload["text"] = {
            "body": (
                f"Aruljothi Auto Spares Tax Invoice {invoice.invoice_number} "
                f"for Order {order.order_number} — Total Rs.{order.total_amount}. "
                "Ride Safe... Ride Better..."
            )
        }

    url = f"https://graph.facebook.com/v20.0/{phone_id}/messages"
    body_bytes = json.dumps(payload).encode("utf-8")

    last_err = ""
    for attempt in range(1, max_retries + 1):
        req = urllib.request.Request(
            url,
            data=body_bytes,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                resp_data = json.loads(resp.read().decode("utf-8") or "{}")
                msgs = resp_data.get("messages") or []
                msg_id = msgs[0].get("id", "") if msgs else ""
                invoice.whatsapp_status = WhatsappDeliveryStatus.SENT
                invoice.whatsapp_message_id = msg_id
                invoice.sent_at = timezone.now()
                invoice.retry_count = attempt - 1
                invoice.last_error = ""
                invoice.save(
                    update_fields=[
                        "whatsapp_status",
                        "whatsapp_message_id",
                        "sent_at",
                        "retry_count",
                        "last_error",
                    ]
                )
                return True
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            last_err = str(exc)[:240]
            invoice.retry_count = attempt
            invoice.last_error = last_err
            if attempt < max_retries:
                time.sleep(0.4 * attempt)

    invoice.whatsapp_status = WhatsappDeliveryStatus.FAILED
    invoice.save(update_fields=["whatsapp_status", "retry_count", "last_error"])
    logger.warning("WhatsApp invoice delivery failed for %s: %s", invoice.invoice_number, last_err)
    return False


def dispatch_invoice_whatsapp_async(invoice_id: int) -> None:
    """Fire-and-forget daemon worker so checkout returns without blocking."""

    def _run() -> None:
        try:
            inv = (
                Invoice.objects.select_related("order")
                .prefetch_related("order__items")
                .filter(pk=invoice_id)
                .first()
            )
            if inv is not None:
                send_invoice_whatsapp(inv, max_retries=3)
        except Exception as exc:
            logger.exception("Async WhatsApp dispatch error: %s", exc)

    t = threading.Thread(target=_run, daemon=True)
    t.start()
