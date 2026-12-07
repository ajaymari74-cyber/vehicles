"""Billing views: Invoice JSON and server-side GST Invoice PDF."""
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.billing.models import Invoice
from apps.billing.pdf import generate_invoice_pdf_bytes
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
        return Response(
            {
                "invoice_number": invoice.invoice_number,
                "order_number": invoice.order.order_number,
                "issued_at": invoice.issued_at.isoformat(),
                "customer_name": invoice.order.customer_name,
                "customer_phone": invoice.order.customer_phone,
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
