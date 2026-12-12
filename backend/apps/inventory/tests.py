"""Phase 4 tests: Staff part finder (shelf/rack/bin), barcode lookup, stock adjust, counter bill, and permission boundaries."""
import pytest
from django.core.management import call_command
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User, UserRole
from apps.catalog.models import Part


@pytest.mark.django_db
def test_staff_part_finder_barcode_stock_adjust_and_permissions() -> None:
    call_command("seed_demo_data")
    staff = User.objects.filter(role=UserRole.STAFF).first()
    customer = User.objects.filter(role=UserRole.CUSTOMER).first()
    part = Part.objects.filter(stock__gte=5).exclude(shelf_no="").first()
    assert part is not None
    initial_stock = part.stock

    # Customer cannot access staff endpoints
    cust_client = APIClient()
    cust_client.force_authenticate(user=customer)
    assert cust_client.get("/api/staff/parts/").status_code == status.HTTP_403_FORBIDDEN

    staff_client = APIClient()
    staff_client.force_authenticate(user=staff)

    # Search by shelf_no returns the exact part with shelf_no, rack_no, bin_no
    resp = staff_client.get(f"/api/staff/parts/?q={part.shelf_no}")
    assert resp.status_code == status.HTTP_200_OK
    assert any(p["id"] == part.id and p["shelf_no"] == part.shelf_no for p in resp.data)

    # Barcode lookup
    bc = staff_client.get(f"/api/staff/parts/by-barcode/{part.barcode}/")
    assert bc.status_code == status.HTTP_200_OK
    assert bc.data["rack_no"] == part.rack_no

    # Staff stock adjustment (+1)
    adj = staff_client.post(
        "/api/staff/stock-adjust/",
        {"part_id": part.id, "qty_change": 1, "reason": "adjustment"},
        format="json",
    )
    assert adj.status_code == status.HTTP_200_OK
    assert adj.data["stock"] == initial_stock + 1

    # Staff cannot delete a part or edit catalog prices directly (admin only)
    assert staff_client.delete(f"/api/parts/{part.id}/").status_code == status.HTTP_403_FORBIDDEN

    # Staff walk-in counter bill generates AJ- invoice
    bill = staff_client.post(
        "/api/staff/counter-bill/",
        {"items": [{"part_id": part.id, "quantity": 1}], "payment_method": "cash"},
        format="json",
    )
    assert bill.status_code == status.HTTP_201_CREATED
    assert bill.data["invoice_number"].startswith("AJ-")
