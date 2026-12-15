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
    assert home.data["shop_info"]["name"] == "Aruljothi Auto Spares"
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
    assert "Aruljothi Auto Spares" in cms.data["content"] or cms.data["title"]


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


@pytest.mark.django_db
def test_v2_catalog_seed_rbac_search_shop_location() -> None:
    from apps.catalog.models import AuditLog, Brand, LocationHistory, PartCategory, VehicleModel

    call_command("seed_catalog")
    assert Brand.objects.count() >= 41
    assert VehicleModel.objects.count() >= 355
    assert PartCategory.objects.filter(parent__isnull=True).count() == 10
    assert PartCategory.objects.filter(parent__isnull=False).count() == 142
    assert Part.objects.count() >= 300

    customer = User.objects.filter(role=UserRole.CUSTOMER).first()
    staff = User.objects.filter(role=UserRole.STAFF).first()
    admin_user = User.objects.filter(role=UserRole.SHOPKEEPER).first()

    sample = Part.objects.filter(stock__gt=0).exclude(shelf_no="").first()
    assert sample is not None

    # Customer / Anonymous NEVER sees shelf/rack, cost_price, or exact stock count
    cust = APIClient()
    cust.force_authenticate(user=customer)
    c_detail = cust.get(f"/api/v1/parts/{sample.id}/")
    assert c_detail.status_code == status.HTTP_200_OK
    for forbidden_key in ("shelf_no", "rack_no", "bin_no", "cost_price", "purchase_price", "stock"):
        assert forbidden_key not in c_detail.data
    assert "stock_label" in c_detail.data

    # Staff sees shelf/rack & exact stock, but NEVER cost_price
    stf = APIClient()
    stf.force_authenticate(user=staff)
    s_detail = stf.get(f"/api/v1/shop/products/{sample.id}/")
    assert s_detail.status_code == status.HTTP_200_OK
    assert s_detail.data["shelf_no"] == sample.shelf_no
    assert s_detail.data["stock"] == sample.stock
    assert "cost_price" not in s_detail.data

    # Staff cannot access Admin-only seed or audit endpoints
    assert stf.get("/api/v1/admin/audit-log/").status_code == status.HTTP_403_FORBIDDEN

    # Admin sees business economics (cost_price, margin_percent, stock_value) + shelf/stock
    adm = APIClient()
    adm.force_authenticate(user=admin_user)
    a_detail = adm.get(f"/api/v1/shop/products/{sample.id}/")
    assert a_detail.status_code == status.HTTP_200_OK
    assert "cost_price" in a_detail.data
    assert "margin_percent" in a_detail.data
    assert "stock_value" in a_detail.data
    assert "discount_percent" in a_detail.data
    assert "savings_amount" in a_detail.data

    # Unified /api/v1/auth/login supports Admin email/password + Staff + OTP
    anon = APIClient()
    admin_login = anon.post(
        "/api/v1/auth/login/",
        {"identifier": "admin@gmail.com", "password": "admin123"},
        format="json",
    )
    assert admin_login.status_code == status.HTTP_200_OK
    assert admin_login.data["user"]["is_admin"] is True
    assert admin_login.data["user"]["email"] == "admin@gmail.com"
    pwd_login = anon.post(
        "/api/v1/auth/login/",
        {"identifier": "+919999999992", "password": "Staff@2026"},
        format="json",
    )
    assert pwd_login.status_code == status.HTTP_200_OK
    assert pwd_login.data["user"]["role"] == UserRole.STAFF

    gmail_staff_login = anon.post(
        "/api/v1/auth/login/",
        {"identifier": "staff@gmail.com", "password": "staff123"},
        format="json",
    )
    assert gmail_staff_login.status_code == status.HTTP_200_OK
    assert gmail_staff_login.data["user"]["role"] == UserRole.STAFF
    assert gmail_staff_login.data["user"]["email"] == "staff@gmail.com"

    otp_req = anon.post("/api/v1/auth/send-otp/", {"phone": "+919999999993"}, format="json")
    assert otp_req.status_code == status.HTTP_200_OK
    otp_login = anon.post(
        "/api/v1/auth/login/",
        {"phone": "+919999999993", "otp": "123456"},
        format="json",
    )
    assert otp_login.status_code == status.HTTP_200_OK
    assert otp_login.data["user"]["role"] == UserRole.CUSTOMER

    # Typo search + location lookup + move location audit trail
    typo = anon.get("/api/v1/search/?q=spendor")
    assert typo.status_code == status.HTTP_200_OK
    assert len(typo.data["models"]) >= 1

    rack_search = stf.get("/api/v1/shop/search/?q=rack 1")
    assert rack_search.status_code == status.HTTP_200_OK
    assert len(rack_search.data["locations"]) >= 1

    move = stf.patch(
        f"/api/v1/shop/products/{sample.id}/location/",
        {"shelf_no": "Z-09", "rack_no": "R-19", "bin_no": "03", "note": "Rebinned"},
        format="json",
    )
    assert move.status_code == status.HTTP_200_OK
    assert LocationHistory.objects.filter(part=sample, new_shelf="Z-09").exists()
    assert AuditLog.objects.filter(action="part.move_location", entity_id=str(sample.id)).exists()

    # No-result demand request
    req = stf.post(
        "/api/v1/shop/part-request/",
        {"query_text": "Karizma XMR Clutch Lever", "note": "Walk-in demand"},
        format="json",
    )
    assert req.status_code == status.HTTP_201_CREATED


@pytest.mark.django_db
def test_seed_catalog_is_idempotent_and_dedupe_merges_aliases() -> None:
    from apps.catalog.models import Brand, PartCategory, VehicleModel, VehicleType
    from apps.catalog.services.catalog_dedupe import (
        audit_catalog_duplicates,
        dedupe_catalog,
    )
    from apps.orders.models import GarageVehicle

    # Running seed_catalog twice must produce zero duplicates
    call_command("seed_catalog")
    first_counts = (
        Brand.objects.count(),
        VehicleModel.objects.count(),
        PartCategory.objects.count(),
    )
    call_command("seed_catalog")
    second_counts = (
        Brand.objects.count(),
        VehicleModel.objects.count(),
        PartCategory.objects.count(),
    )
    assert first_counts == second_counts
    audit = audit_catalog_duplicates()
    assert audit["duplicate_brands"] == []
    assert audit["duplicate_models"] == []
    assert audit["duplicate_categories"] == []
    assert audit["duplicate_subcategories"] == []

    # Simulate legacy alias brands (Hero / Hero Motors / Hero MotoCorp) & verify merge
    vt_2w = VehicleType.objects.filter(slug="2w").first() or VehicleType.objects.first()
    hero_canon = Brand.objects.filter(name="Hero MotoCorp").first()
    assert hero_canon is not None
    alias_brand = Brand.objects.bulk_create(
        [
            Brand(
                vehicle_type=vt_2w,
                name="Hero Motors",
                slug="hero-motors-legacy",
                sort_order=99,
            )
        ]
    )[0]
    alias_model = VehicleModel.objects.bulk_create(
        [
            VehicleModel(
                brand=alias_brand,
                name="Splendor Alias Test",
                slug="splendor-alias-test",
                segment="Commuter",
            )
        ]
    )[0]
    alias_variant = VehicleVariant.objects.create(
        model=alias_model,
        name="Standard",
        year_from=2020,
        year_to=2026,
    )
    customer = User.objects.filter(role=UserRole.CUSTOMER).first()
    if customer is None:
        customer = User.objects.create_user(
            phone="+919999999988", name="Test Buyer", role=UserRole.CUSTOMER
        )
    garage = GarageVehicle.objects.create(
        user=customer,
        variant=alias_variant,
        nickname="Daily Commuter",
    )

    dry_summary = dedupe_catalog(dry_run=True)
    assert dry_summary["brands_merged"] >= 1
    assert Brand.objects.filter(id=alias_brand.id).exists()

    live_summary = dedupe_catalog(dry_run=False)
    assert live_summary["brands_merged"] >= 1
    assert not Brand.objects.filter(id=alias_brand.id).exists()
    alias_model.refresh_from_db()
    garage.refresh_from_db()
    assert alias_model.brand_id == hero_canon.id
    assert garage.variant.model.brand_id == hero_canon.id
    assert audit_catalog_duplicates()["duplicate_brands"] == []


@pytest.mark.django_db
def test_customer_and_staff_never_see_cost_price_or_margin() -> None:
    call_command("seed_demo_data")
    customer = User.objects.filter(role=UserRole.CUSTOMER).first()
    staff = User.objects.filter(role=UserRole.STAFF).first()
    sample = Part.objects.filter(stock__gt=0).first()
    assert sample is not None
    forbidden = {"cost_price", "margin_percent", "stock_value", "sold_30d", "is_dead_stock"}

    for role_user in (None, customer, staff):
        c = APIClient()
        if role_user is not None:
            c.force_authenticate(user=role_user)
        for url in (
            "/api/v1/parts/",
            f"/api/v1/parts/{sample.id}/",
            "/api/v1/home/",
            f"/api/v1/search/?q={sample.sku}",
        ):
            r = c.get(url)
            assert r.status_code == status.HTTP_200_OK
            payload_str = str(r.data)
            for key in forbidden:
                assert f"'{key}'" not in payload_str

    # Staff internal endpoint also hides cost_price/margin_percent
    stf = APIClient()
    stf.force_authenticate(user=staff)
    for url in ("/api/v1/staff/parts/", f"/api/v1/shop/products/{sample.id}/"):
        r = stf.get(url)
        assert r.status_code == status.HTTP_200_OK
        payload_str = str(r.data)
        for key in forbidden:
            assert f"'{key}'" not in payload_str


@pytest.mark.django_db
def test_shop_enquiry_banner_schedule_and_company_info() -> None:
    from datetime import timedelta
    from django.utils import timezone
    from apps.catalog.models import Banner

    call_command("seed_demo_data")
    anon = APIClient()
    info = anon.get("/api/v1/shop-info/")
    assert info.status_code == status.HTTP_200_OK
    assert info.data["name"] == "Aruljothi Auto Spares"
    assert "Lakshmangudi" in info.data["address"]
    assert info.data["phone"] == "7708805630"
    assert info.data["whatsapp"] == "8056992976"

    # Expired banner is hidden from public banners list
    expired = Banner.objects.create(
        title="EXPIRED TEST BANNER",
        subtitle="Should not show publicly",
        ends_at=timezone.now() - timedelta(days=1),
        is_active=True,
    )
    pub_banners = anon.get("/api/v1/banners/")
    assert pub_banners.status_code == status.HTTP_200_OK
    assert all(b["id"] != expired.id for b in pub_banners.data)

    # Rate-limited enquiry & account deletion request endpoint
    res = anon.post(
        "/api/v1/shop-enquiry/",
        {
            "name": "Karthik",
            "phone": "+919876543210",
            "message": "Need account deletion",
            "enquiry_type": "deletion",
        },
        format="json",
    )
    assert res.status_code == status.HTTP_201_CREATED
    assert res.data["enquiry_type"] == "deletion"

    shopkeeper = User.objects.filter(role=UserRole.SHOPKEEPER).first()
    adm = APIClient()
    adm.force_authenticate(user=shopkeeper)
    adm_list = adm.get("/api/v1/admin/shop-enquiries/")
    assert adm_list.status_code == status.HTTP_200_OK
    assert any(item["enquiry_type"] == "deletion" for item in adm_list.data)
