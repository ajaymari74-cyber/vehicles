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


@pytest.mark.django_db
def test_cart_and_checkout_rejected_for_admin_and_staff() -> None:
    call_command("seed_demo_data")
    shopkeeper = User.objects.filter(role=UserRole.SHOPKEEPER).first()
    staff = User.objects.filter(role=UserRole.STAFF).first()
    part = Part.objects.filter(stock__gte=5).first()

    for internal_user in (shopkeeper, staff):
        client = APIClient()
        client.force_authenticate(user=internal_user)
        assert client.get("/api/v1/cart/").status_code == status.HTTP_403_FORBIDDEN
        add_resp = client.post(
            "/api/v1/cart/items/",
            {"part_id": part.id, "quantity": 1},
            format="json",
        )
        assert add_resp.status_code == status.HTTP_403_FORBIDDEN
        assert "Counter Billing" in str(add_resp.data)
        assert (
            client.post(
                "/api/v1/checkout/",
                {"fulfillment_type": "pickup", "payment_method": "cod"},
                format="json",
            ).status_code
            == status.HTTP_403_FORBIDDEN
        )
        assert (
            client.post(
                "/api/v1/coupons/validate/",
                {"code": "RIDE10", "amount": "500.00"},
                format="json",
            ).status_code
            == status.HTTP_403_FORBIDDEN
        )
        # Counter billing (POS) must remain allowed
        pos_resp = client.post(
            "/api/v1/pos/bills/",
            {"items": [{"part_id": part.id, "quantity": 1}], "payment_method": "cash"},
            format="json",
        )
        assert pos_resp.status_code == status.HTTP_201_CREATED


@pytest.mark.django_db
def test_order_cost_snapshot_profit_and_admin_dashboard_aggregation() -> None:
    from decimal import Decimal
    from django.core.cache import cache

    call_command("seed_demo_data")
    cache.clear()
    shopkeeper = User.objects.filter(role=UserRole.SHOPKEEPER).first()
    staff = User.objects.filter(role=UserRole.STAFF).first()
    customer = User.objects.filter(role=UserRole.CUSTOMER).first()

    part = Part.objects.filter(stock__gte=5).first()
    part.cost_price = Decimal("600.00")
    part.price = Decimal("1000.00")
    part.mrp = Decimal("1200.00")
    part.save(update_fields=["cost_price", "price", "mrp"])

    # Staff creates walk-in counter sale of 2 units (cost snapshot = 600, sell = 1000)
    pos_client = APIClient()
    pos_client.force_authenticate(user=staff)
    bill = pos_client.post(
        "/api/v1/pos/bills/",
        {"items": [{"part_id": part.id, "quantity": 2}], "payment_method": "cash"},
        format="json",
    )
    assert bill.status_code == status.HTTP_201_CREATED
    order_id = bill.data["id"]
    # Staff NEVER sees cost_price_snapshot or profit in order payload
    assert "order_total_profit" not in bill.data
    assert "cost_price_snapshot" not in bill.data["items"][0]

    # Edit part cost_price AFTER sale -> order's historical cost snapshot stays 600.00
    part.cost_price = Decimal("950.00")
    part.save(update_fields=["cost_price"])

    adm_client = APIClient()
    adm_client.force_authenticate(user=shopkeeper)
    adm_order = adm_client.get(f"/api/v1/orders/{order_id}/")
    assert adm_order.status_code == status.HTTP_200_OK
    assert Decimal(adm_order.data["order_total_cost"]) == Decimal("1200.00")
    assert Decimal(adm_order.data["order_total_profit"]) == Decimal("800.00")
    assert Decimal(adm_order.data["items"][0]["cost_price_snapshot"]) == Decimal("600.00")
    assert Decimal(adm_order.data["items"][0]["item_profit"]) == Decimal("800.00")

    # Customer also never sees profit or cost_price_snapshot
    cust_client = APIClient()
    cust_client.force_authenticate(user=customer)
    assert cust_client.get("/api/v1/reports/dashboard/").status_code == status.HTTP_403_FORBIDDEN
    assert pos_client.get("/api/v1/reports/dashboard/").status_code == status.HTTP_403_FORBIDDEN

    dash = adm_client.get("/api/v1/reports/dashboard/?range=today&fresh=1")
    assert dash.status_code == status.HTTP_200_OK
    kpis = dash.data["kpis"]
    expected_sales = Decimal(kpis["total_sales"])
    expected_cost = Decimal(kpis["total_purchase_cost"])
    expected_profit = Decimal(kpis["gross_profit"])
    assert expected_cost == Decimal("1200.00")
    assert expected_profit == expected_sales - expected_cost
    assert kpis["walkin_orders"] == 1
    assert Decimal(kpis["stock_value_buy"]) > 0
    assert "top_profitable_parts" in dash.data["profit_insights"]
    assert "active_coupons" in dash.data["offers_summary"]
    assert "recent_orders" in dash.data["operations"]
    assert "daily_series" in dash.data["charts"]
