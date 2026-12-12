"""Phase 3 tests: checkout, POS idempotency, last-item stock race condition, cancellation, PDF."""
from concurrent.futures import ThreadPoolExecutor

import pytest
from django.core.management import call_command
from django.db import connections
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import Address, User, UserRole
from apps.catalog.models import Part
from apps.orders.models import OrderStatus
from apps.orders.services import create_pos_bill


@pytest.mark.django_db
def test_checkout_cancellation_and_invoice_pdf() -> None:
    call_command("seed_demo_data")
    customer = User.objects.filter(role=UserRole.CUSTOMER).first()
    shopkeeper = User.objects.filter(role=UserRole.SHOPKEEPER).first()
    part = Part.objects.filter(stock__gte=5).first()
    initial_stock = part.stock
    address = Address.objects.filter(user=customer).first()

    client = APIClient()
    client.force_authenticate(user=customer)
    client.delete("/api/cart/")

    # Add to cart
    add_resp = client.post(
        "/api/cart/items/",
        {"part_id": part.id, "quantity": 2},
        format="json",
    )
    assert add_resp.status_code == status.HTTP_200_OK
    assert add_resp.data["item_count"] == 2

    # Checkout
    checkout_resp = client.post(
        "/api/checkout/",
        {
            "address_id": address.id,
            "fulfillment_type": "delivery",
            "payment_method": "upi",
        },
        format="json",
    )
    assert checkout_resp.status_code == status.HTTP_201_CREATED
    order_id = checkout_resp.data["id"]
    assert checkout_resp.data["payment_status"] == "paid"
    assert checkout_resp.data["invoice_number"].startswith("AJ-")

    part.refresh_from_db()
    assert part.stock == initial_stock - 2

    # Invoice JSON & PDF
    inv_json = client.get(f"/api/orders/{order_id}/invoice/")
    assert inv_json.status_code == status.HTTP_200_OK
    inv_pdf = client.get(f"/api/orders/{order_id}/invoice.pdf")
    assert inv_pdf.status_code == status.HTTP_200_OK
    assert inv_pdf["Content-Type"] == "application/pdf"
    assert inv_pdf.content.startswith(b"%PDF")

    # Cancel restores stock
    cancel_resp = client.post(f"/api/orders/{order_id}/cancel/")
    assert cancel_resp.status_code == status.HTTP_200_OK
    assert cancel_resp.data["status"] == OrderStatus.CANCELLED
    assert cancel_resp.data["payment_status"] == "refunded"
    part.refresh_from_db()
    assert part.stock == initial_stock

    # Reports summary accessible to shopkeeper
    client.force_authenticate(user=shopkeeper)
    rep = client.get("/api/reports/summary/?range=today")
    assert rep.status_code == status.HTTP_200_OK
    assert "low_stock_count" in rep.data


@pytest.mark.django_db
def test_pos_bill_idempotency() -> None:
    call_command("seed_demo_data")
    staff = User.objects.filter(role=UserRole.STAFF).first()
    part = Part.objects.filter(stock__gte=5).first()
    before = part.stock

    client = APIClient()
    client.force_authenticate(user=staff)

    payload = {
        "items": [{"part_id": part.id, "quantity": 1}],
        "payment_method": "cash",
        "idempotency_key": "offline-pos-uuid-12345",
    }
    r1 = client.post("/api/pos/bills/", payload, format="json")
    r2 = client.post("/api/pos/bills/", payload, format="json")
    assert r1.status_code == status.HTTP_201_CREATED
    assert r2.status_code == status.HTTP_201_CREATED
    assert r1.data["id"] == r2.data["id"]

    part.refresh_from_db()
    assert part.stock == before - 1


@pytest.mark.django_db(transaction=True)
def test_concurrent_last_item_oversell_prevented() -> None:
    call_command("seed_demo_data")
    staff = User.objects.filter(role=UserRole.STAFF).first()
    part = Part.objects.first()
    part.stock = 1
    part.save(update_fields=["stock"])

    def attempt_buy(idx: int) -> bool:
        connections.close_all()
        try:
            create_pos_bill(
                staff_user=staff,
                items=[{"part_id": part.id, "quantity": 1}],
                idempotency_key=f"race-{idx}",
            )
            return True
        except Exception:
            return False
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt_buy, [1, 2]))

    assert results.count(True) == 1
    assert results.count(False) == 1
    part.refresh_from_db()
    assert part.stock == 0


@pytest.mark.django_db
def test_phase3_coupon_razorpay_whatsapp_resend_and_reorder() -> None:
    call_command("seed_demo_data")
    customer = User.objects.filter(role=UserRole.CUSTOMER).first()
    part = Part.objects.filter(stock__gte=4, price__gte=500).first()
    address = Address.objects.filter(user=customer).first()

    client = APIClient()
    client.force_authenticate(user=customer)
    client.delete("/api/cart/")
    client.post("/api/cart/items/", {"part_id": part.id, "quantity": 2}, format="json")

    coupon_resp = client.post(
        "/api/coupons/validate/",
        {"code": "RIDE10", "amount": str(part.price * 2), "fulfillment_type": "delivery"},
        format="json",
    )
    assert coupon_resp.status_code == status.HTTP_200_OK
    assert coupon_resp.data["valid"] is True

    co = client.post(
        "/api/checkout/",
        {
            "address_id": address.id,
            "fulfillment_type": "delivery",
            "payment_method": "upi",
            "coupon_code": "RIDE10",
            "whatsapp_number": "+919999999993",
        },
        format="json",
    )
    assert co.status_code == status.HTTP_201_CREATED
    order_id = co.data["id"]
    assert co.data["coupon_code"] == "RIDE10"

    rzp_order = client.post("/api/payments/create-order/", {"order_id": order_id}, format="json")
    assert rzp_order.status_code == status.HTTP_200_OK
    assert rzp_order.data["razorpay_order_id"]

    verify = client.post(
        "/api/payments/verify/",
        {
            "order_id": order_id,
            "provider": "dummy",
            "razorpay_order_id": rzp_order.data["razorpay_order_id"],
            "razorpay_payment_id": "pay_TEST123",
            "method": "upi",
        },
        format="json",
    )
    assert verify.status_code == status.HTTP_200_OK
    assert verify.data["verified"] is True

    resend = client.post(f"/api/orders/{order_id}/invoice/resend-whatsapp/", {}, format="json")
    assert resend.status_code == status.HTTP_200_OK
    assert resend.data["invoice_number"].startswith("AJ-")

    reorder = client.post(f"/api/orders/{order_id}/reorder/")
    assert reorder.status_code == status.HTTP_200_OK
    assert reorder.data["item_count"] >= 1
