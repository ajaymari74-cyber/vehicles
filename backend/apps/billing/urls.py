"""Billing & Payments URLs."""
from django.urls import path

from apps.billing.views import (
    OrderInvoiceJsonView,
    OrderInvoicePdfView,
    RazorpayCreateOrderView,
    RazorpayVerifyPaymentView,
    RazorpayWebhookView,
    ResendInvoiceWhatsappView,
)

urlpatterns = [
    path("orders/<int:pk>/invoice/", OrderInvoiceJsonView.as_view(), name="order-invoice-json"),
    path("orders/<int:pk>/invoice.pdf", OrderInvoicePdfView.as_view(), name="order-invoice-pdf"),
    path(
        "orders/<int:pk>/invoice/resend-whatsapp/",
        ResendInvoiceWhatsappView.as_view(),
        name="order-invoice-resend-whatsapp",
    ),
    path("payments/create-order/", RazorpayCreateOrderView.as_view(), name="payments-create-order"),
    path("payments/verify/", RazorpayVerifyPaymentView.as_view(), name="payments-verify"),
    path("payments/webhook/", RazorpayWebhookView.as_view(), name="payments-webhook"),
]
