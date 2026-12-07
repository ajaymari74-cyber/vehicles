"""Phase 2 tests: catalog filtering, compatibility lookup, and atomic stock ledger."""
import pytest
from django.core.management import call_command
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User, UserRole
from apps.catalog.models import Part, VehicleVariant
from apps.inventory.models import StockMovement, StockMovementReason


@pytest.mark.django_db
def test_seed_demo_data_and_compatibility_lookup() -> None:
    call_command("seed_demo_data")
    assert Part.objects.count() >= 50

    client = APIClient()
    ev_variant = VehicleVariant.objects.filter(fuel_type="ev").first()
    assert ev_variant is not None

    resp = client.get(f"/api/parts/compatible/?variant={ev_variant.id}")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["count"] >= 5
    for item in resp.data["results"]:
        assert item["is_compatible"] is True

    # Lookup by barcode
    sample_part = Part.objects.first()
    lookup_resp = client.get(f"/api/parts/lookup/?barcode={sample_part.barcode}")
    assert lookup_resp.status_code == status.HTTP_200_OK
    assert lookup_resp.data["sku"] == sample_part.sku


@pytest.mark.django_db
def test_stock_ledger_tracks_every_adjustment() -> None:
    call_command("seed_demo_data")
    part = Part.objects.first()
    initial_stock = part.stock
    shopkeeper = User.objects.filter(role=UserRole.SHOPKEEPER).first()

    client = APIClient()
    client.force_authenticate(user=shopkeeper)

    # Adjust via API
    resp = client.post(
        f"/api/parts/{part.id}/adjust-stock/",
        {"qty_change": -2, "reason": StockMovementReason.ADJUSTMENT, "note": "Damaged box"},
        format="json",
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["stock"] == initial_stock - 2

    latest = StockMovement.objects.filter(part=part).first()
    assert latest is not None
    assert latest.qty_change == -2
    assert latest.stock_before == initial_stock
    assert latest.stock_after == initial_stock - 2

    # Negative stock should be rejected
    bad_resp = client.post(
        f"/api/parts/{part.id}/adjust-stock/",
        {"qty_change": -(initial_stock + 50), "reason": StockMovementReason.ADJUSTMENT},
        format="json",
    )
    assert bad_resp.status_code == status.HTTP_400_BAD_REQUEST
    part.refresh_from_db()
    assert part.stock == initial_stock - 2
