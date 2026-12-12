"""Billing models: Payment and GST Invoice."""
from django.db import models

from apps.orders.models import Order


class Payment(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="payments")
    provider = models.CharField(max_length=30, default="dummy")
    method = models.CharField(max_length=30, default="upi")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=20, default="paid")
    transaction_id = models.CharField(max_length=100, db_index=True)
    raw_payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.transaction_id} ({self.status})"


class WhatsappDeliveryStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    SENT = "sent", "Sent"
    FAILED = "failed", "Failed"


class Invoice(models.Model):
    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name="invoice")
    invoice_number = models.CharField(max_length=32, unique=True, db_index=True)
    issued_at = models.DateTimeField(auto_now_add=True)
    gst_breakup = models.JSONField(default=dict, blank=True)
    pdf_file = models.FileField(upload_to="invoices/", null=True, blank=True)
    whatsapp_status = models.CharField(
        max_length=20,
        choices=WhatsappDeliveryStatus.choices,
        default=WhatsappDeliveryStatus.PENDING,
    )
    whatsapp_message_id = models.CharField(max_length=120, blank=True, default="")
    sent_at = models.DateTimeField(null=True, blank=True)
    retry_count = models.PositiveSmallIntegerField(default=0)
    last_error = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        ordering = ["-issued_at"]

    def __str__(self) -> str:
        return self.invoice_number
