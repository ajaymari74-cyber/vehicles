"""Billing URLs."""
from django.urls import path

from apps.billing.views import OrderInvoiceJsonView, OrderInvoicePdfView

urlpatterns = [
    path("orders/<int:pk>/invoice/", OrderInvoiceJsonView.as_view(), name="order-invoice-json"),
    path("orders/<int:pk>/invoice.pdf", OrderInvoicePdfView.as_view(), name="order-invoice-pdf"),
]
