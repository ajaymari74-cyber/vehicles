"""Billing & Payment views: GST Invoice JSON/PDF, WhatsApp resend, and Razorpay verification."""
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.billing.models import Invoice
from apps.billing.pdf import generate_invoice_pdf_bytes
from apps.billing.services import (
    create_razorpay_order_payload,
    finalize_verified_payment,
    verify_razorpay_signature,
    verify_webhook_signature,
)
from apps.billing.whatsapp import send_invoice_whatsapp
from apps.orders.models import Order


def _get_authorized_invoice(request, order_id: int) -> Invoice | None:
    order = get_object_or_404(
        Order.objects.select_related("invoice").prefetch_related("items"),
        pk=order_id,
    )
    if (
        order.customer != request.user
        and request.user.role not in ("shopkeeper", "staff")
        and not request.user.is_superuser
    ):
        return None
    return get_object_or_404(Invoice, order=order)


class OrderInvoiceJsonView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(summary="Get GST invoice JSON for an order", tags=["Billing"])
    def get(self, request, pk: int) -> Response:
        invoice = _get_authorized_invoice(request, pk)
        if invoice is None:
            return Response(status=status.HTTP_403_FORBIDDEN)
        pdf_url = ""
        if invoice.pdf_file:
            try:
                pdf_url = request.build_absolute_uri(invoice.pdf_file.url)
            except Exception:
                pdf_url = ""
        return Response(
            {
                "invoice_number": invoice.invoice_number,
                "order_number": invoice.order.order_number,
                "issued_at": invoice.issued_at.isoformat(),
                "customer_name": invoice.order.customer_name,
                "customer_phone": invoice.order.customer_phone,
                "whatsapp_number": invoice.order.whatsapp_number or invoice.order.customer_phone,
                "whatsapp_status": invoice.whatsapp_status,
                "whatsapp_message_id": invoice.whatsapp_message_id,
                "sent_at": invoice.sent_at.isoformat() if invoice.sent_at else None,
                "last_error": invoice.last_error,
                "pdf_url": pdf_url,
                "gst_breakup": invoice.gst_breakup,
            }
        )


class OrderInvoicePdfView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(summary="Download GST Invoice PDF for an order", tags=["Billing"])
    def get(self, request, pk: int) -> HttpResponse:
        invoice = _get_authorized_invoice(request, pk)
        if invoice is None:
            return HttpResponse(status=403)
        pdf_bytes = generate_invoice_pdf_bytes(invoice)
        response = HttpResponse(pdf_bytes, content_type="application/pdf")
        response["Content-Disposition"] = (
            f'attachment; filename="{invoice.invoice_number}.pdf"'
        )
        return response


class ResendInvoiceWhatsappView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(summary="Resend GST Invoice PDF to customer WhatsApp", tags=["Billing"])
    def post(self, request, pk: int) -> Response:
        invoice = _get_authorized_invoice(request, pk)
        if invoice is None:
            return Response(status=status.HTTP_403_FORBIDDEN)
        custom_wa = (request.data.get("whatsapp_number") or "").strip()
        if custom_wa:
            invoice.order.whatsapp_number = custom_wa
            invoice.order.save(update_fields=["whatsapp_number", "updated_at"])
        sent = send_invoice_whatsapp(invoice, max_retries=3)
        invoice.refresh_from_db()
        return Response(
            {
                "sent": sent,
                "invoice_number": invoice.invoice_number,
                "whatsapp_number": invoice.order.whatsapp_number or invoice.order.customer_phone,
                "whatsapp_status": invoice.whatsapp_status,
                "whatsapp_message_id": invoice.whatsapp_message_id,
                "last_error": invoice.last_error,
            }
        )


class RazorpayCreateOrderView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(summary="Create Razorpay (or dummy fallback) payment order", tags=["Payments"])
    def post(self, request) -> Response:
        order_id = request.data.get("order_id")
        order = get_object_or_404(Order, pk=order_id)
        if (
            order.customer != request.user
            and request.user.role not in ("shopkeeper", "staff")
            and not request.user.is_superuser
        ):
            return Response(status=status.HTTP_403_FORBIDDEN)
        return Response(create_razorpay_order_payload(order))


class RazorpayVerifyPaymentView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(summary="Verify Razorpay signature and finalize paid invoice + WhatsApp", tags=["Payments"])
    def post(self, request) -> Response:
        order_id = request.data.get("order_id")
        order = get_object_or_404(Order, pk=order_id)
        if (
            order.customer != request.user
            and request.user.role not in ("shopkeeper", "staff")
            and not request.user.is_superuser
        ):
            return Response(status=status.HTTP_403_FORBIDDEN)

        provider = str(request.data.get("provider", "razorpay"))
        rzp_order_id = str(request.data.get("razorpay_order_id", "")).strip()
        rzp_payment_id = str(request.data.get("razorpay_payment_id", "")).strip()
        rzp_signature = str(request.data.get("razorpay_signature", "")).strip()
        method = str(request.data.get("method", "upi")).strip() or "upi"

        if provider == "razorpay" and not verify_razorpay_signature(
            razorpay_order_id=rzp_order_id,
            razorpay_payment_id=rzp_payment_id,
            razorpay_signature=rzp_signature,
        ):
            return Response(
                {"detail": "Invalid Razorpay payment signature."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        txn_id = rzp_payment_id or f"PAY-{order.order_number}"
        invoice = finalize_verified_payment(
            order=order,
            provider=provider,
            method=method,
            transaction_id=txn_id,
            raw_payload={
                "razorpay_order_id": rzp_order_id,
                "razorpay_payment_id": rzp_payment_id,
            },
        )
        return Response(
            {
                "verified": True,
                "order_id": order.id,
                "order_number": order.order_number,
                "invoice_number": invoice.invoice_number,
                "whatsapp_status": invoice.whatsapp_status,
            }
        )


class RazorpayWebhookView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(summary="Idempotent Razorpay webhook receiver", tags=["Payments"])
    def post(self, request) -> Response:
        signature = request.headers.get("X-Razorpay-Signature", "")
        if not verify_webhook_signature(body_bytes=request.body, signature=signature):
            return Response({"detail": "Invalid signature."}, status=status.HTTP_400_BAD_REQUEST)

        payload = request.data if isinstance(request.data, dict) else {}
        event = payload.get("event")
        if event == "payment.captured":
            entity = (payload.get("payload") or {}).get("payment", {}).get("entity", {})
            notes = entity.get("notes") or {}
            order_id = notes.get("order_id")
            if order_id:
                order = Order.objects.filter(pk=order_id).first()
                if order:
                    finalize_verified_payment(
                        order=order,
                        provider="razorpay",
                        method=str(entity.get("method", "upi")),
                        transaction_id=str(entity.get("id", f"WH-{order.order_number}")),
                        raw_payload=entity,
                    )
        return Response({"status": "ok"})
