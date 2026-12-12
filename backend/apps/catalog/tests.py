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


@pytest.mark.django_db
def test_phase2_browse_home_search_reviews_cms_and_shelf_visibility() -> None:
    call_command("seed_demo_data")
    customer = User.objects.filter(role=UserRole.CUSTOMER).first()
    staff = User.objects.filter(role=UserRole.STAFF).first()

    anon = APIClient()
    home = anon.get("/api/home/")
    assert home.status_code == status.HTTP_200_OK
    assert len(home.data["brands"]) >= 10
    assert len(home.data["banners"]) >= 1
    assert len(home.data["arriving_soon"]) >= 1
    assert home.data["shop_info"]["name"] == "Arul Jothi"
    # Customers / anonymous users must NEVER see internal warehouse shelf/rack fields
    sample_home_part = home.data["popular_parts"][0]
    assert "shelf_no" not in sample_home_part
    assert "rack_no" not in sample_home_part

    # Staff DOES see shelf_no & rack_no
    staff_client = APIClient()
    staff_client.force_authenticate(user=staff)
    staff_parts = staff_client.get("/api/parts/")
    assert staff_parts.status_code == status.HTTP_200_OK
    assert "shelf_no" in staff_parts.data["results"][0]

    # Global search & brand models & related & reviews & notify-me & CMS
    search = anon.get("/api/search/?q=Splendor")
    assert search.status_code == status.HTTP_200_OK
    assert len(search.data["models"]) >= 1

    brand_id = home.data["brands"][0]["id"]
    models_resp = anon.get(f"/api/brands/{brand_id}/models/")
    assert models_resp.status_code == status.HTTP_200_OK
    assert len(models_resp.data) >= 1

    part_id = sample_home_part["id"]
    related_resp = anon.get(f"/api/parts/{part_id}/related/")
    assert related_resp.status_code == status.HTTP_200_OK

    cust_client = APIClient()
    cust_client.force_authenticate(user=customer)
    rev = cust_client.post(
        f"/api/parts/{part_id}/reviews/",
        {"rating": 5, "comment": "Genuine part fits cleanly"},
        format="json",
    )
    assert rev.status_code == status.HTTP_201_CREATED

    notify = cust_client.post("/api/notify-me/", {"part_id": part_id}, format="json")
    assert notify.status_code in (status.HTTP_200_OK, status.HTTP_201_CREATED)
    assert notify.data["notified"] is True

    cms = anon.get("/api/cms/terms/")
    assert cms.status_code == status.HTTP_200_OK
    assert "Arul Jothi" in cms.data["content"] or cms.data["title"]


@pytest.mark.django_db
def test_phase5_admin_crud_bulk_import_upcoming_receive_and_settings() -> None:
    call_command("seed_demo_data")
    shopkeeper = User.objects.filter(role=UserRole.SHOPKEEPER).first()
    customer = User.objects.filter(role=UserRole.CUSTOMER).first()
    staff = User.objects.filter(role=UserRole.STAFF).first()
    part = Part.objects.first()

    # Staff cannot access admin settings or upcoming-stock receive
    staff_client = APIClient()
    staff_client.force_authenticate(user=staff)
    assert staff_client.get("/api/admin/shop-settings/").status_code == status.HTTP_403_FORBIDDEN

    admin = APIClient()
    admin.force_authenticate(user=shopkeeper)

    # Toggle availability
    av = admin.patch(
        f"/api/parts/{part.id}/availability/",
        {"availability": "out_of_stock"},
        format="json",
    )
    assert av.status_code == status.HTTP_200_OK
    assert av.data["availability"] == "out_of_stock"

    # Bulk CSV preview + commit
    csv_payload = "sku,name,category,brand_name,part_number,price,mrp,stock,shelf_no,rack_no\nAJ-CSV-1,NGK Spark Plug,Spark Plugs,NGK,NGK-1,195,240,12,D-03,R-08"
    prev = admin.post(
        "/api/parts/bulk-import/",
        {"csv_text": csv_payload, "preview": True},
        format="json",
    )
    assert prev.status_code == status.HTTP_200_OK
    assert prev.data["valid_count"] == 1

    commit = admin.post(
        "/api/parts/bulk-import/",
        {"csv_text": csv_payload, "preview": False},
        format="json",
    )
    assert commit.status_code == status.HTTP_201_CREATED
    assert Part.objects.filter(sku="AJ-CSV-1").exists()

    # Customer NotifyMe -> Admin marks upcoming stock received -> stock updates + notification created
    cust = APIClient()
    cust.force_authenticate(user=customer)
    cust.post("/api/notify-me/", {"part_id": part.id}, format="json")

    up_create = admin.post(
        "/api/upcoming-stocks/",
        {"part": part.id, "expected_qty": 15, "expected_date": "2026-12-28", "supplier_name": "TVS Dist"},
        format="json",
    )
    assert up_create.status_code == status.HTTP_201_CREATED
    up_id = up_create.data["id"]
    before_stock = part.stock

    rec = admin.post(f"/api/upcoming-stocks/{up_id}/receive/", {}, format="json")
    assert rec.status_code == status.HTTP_200_OK
    assert rec.data["new_stock"] == before_stock + 15
    assert rec.data["notified_customers"] >= 1

    # Admin shop settings + coupons + banners CRUD
    shop_upd = admin.put(
        "/api/admin/shop-settings/",
        {"tagline": "Genuine Parts. Every Ride. Tamil Nadu."},
        format="json",
    )
    assert shop_upd.status_code == status.HTTP_200_OK
    assert "Tamil Nadu" in shop_upd.data["tagline"]

    coup = admin.post(
        "/api/coupons/",
        {"code": "BIKE50", "discount_type": "flat", "value": "50.00", "min_amount": "300.00"},
        format="json",
    )
    assert coup.status_code == status.HTTP_201_CREATED
