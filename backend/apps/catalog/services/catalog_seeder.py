"""Idempotent Indian 2-wheeler catalog & starter product seeder powered by catalog_seed.json."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
import json
from pathlib import Path
import re

from django.utils import timezone
from django.utils.text import slugify

from apps.accounts.models import Address, CustomerProfile, User, UserRole
from apps.catalog.normalization import (
    normalize_brand_key,
    normalize_category_key,
    normalize_model_key,
)
from apps.catalog.management.commands._catalog_seed_data import (
    BANNERS_SEED,
    CMS_SEED,
    COUPONS_SEED,
    PARTS_SEED,
)
from apps.catalog.models import (
    Banner,
    Brand,
    CMSPage,
    Coupon,
    FuelType,
    Part,
    PartAvailability,
    PartCategory,
    PartCompatibility,
    PartRequest,
    PartVariant,
    Review,
    ShopSettings,
    UpcomingStock,
    VehicleModel,
    VehicleType,
    VehicleVariant,
)
from apps.inventory.models import StockMovement, StockMovementReason, Supplier

SEED_JSON_PATH = Path(__file__).resolve().parent.parent / "data" / "catalog_seed.json"

CATEGORY_META = {
    "Tyres, Wheels & Tubes": ("tire_repair", "A", Decimal("890.00"), Decimal("2450.00"), "18.00", "4011"),
    "Oils, Lubricants & Fluids": ("oil_barrel", "B", Decimal("240.00"), Decimal("780.00"), "18.00", "2710"),
    "Electronic & Electrical Accessories": ("electrical_services", "C", Decimal("180.00"), Decimal("1650.00"), "18.00", "8512"),
    "Body Parts & Styling (Fairings & Panels)": ("two_wheeler", "D", Decimal("290.00"), Decimal("2200.00"), "28.00", "8714"),
    "Protection & Crash Guards": ("shield", "F", Decimal("450.00"), Decimal("2890.00"), "18.00", "8714"),
    "Mechanical & Engine Spare Parts": ("engineering", "E", Decimal("190.00"), Decimal("1850.00"), "28.00", "8714"),
    "Braking & Suspension Parts": ("build_circle", "E", Decimal("220.00"), Decimal("2100.00"), "28.00", "8714"),
    "Exhaust & Performance Parts": ("speed", "F", Decimal("650.00"), Decimal("4800.00"), "28.00", "8714"),
    "Touring & Luggage Accessories": ("luggage", "G", Decimal("790.00"), Decimal("4500.00"), "18.00", "8714"),
    "Rider Safety Gear & Maintenance Tools": ("sports_motorsports", "G", Decimal("340.00"), Decimal("3900.00"), "18.00", "6506"),
}

PART_BRANDS_BY_TOP = {
    "Tyres, Wheels & Tubes": ["MRF", "CEAT", "TVS Eurogrip"],
    "Oils, Lubricants & Fluids": ["Castrol", "Motul", "Shell Advance"],
    "Electronic & Electrical Accessories": ["Uno Minda", "Exide", "Bosch"],
    "Body Parts & Styling (Fairings & Panels)": ["Hero Genuine", "Honda Genuine", "Bajaj Genuine"],
    "Protection & Crash Guards": ["Zana", "MotoTorque", "Royal Enfield Genuine"],
    "Mechanical & Engine Spare Parts": ["Rolon", "FCC", "NGK"],
    "Braking & Suspension Parts": ["Brembo", "ASK Genuine", "Gabriel"],
    "Exhaust & Performance Parts": ["MotoWings", "Red Rooster", "AEW"],
    "Touring & Luggage Accessories": ["Viaterra", "Rynox", "Carbonado"],
    "Rider Safety Gear & Maintenance Tools": ["Studds", "Axor", "Rynox"],
}

LEAF_IMAGE_TOKENS = {}


def _infer_engine_cc(model_name: str, segment: str) -> str:
    if "electric" in segment.lower() or "ev" in segment.lower() or "vida" in segment.lower():
        return "Electric"
    m = re.search(r"\b(100|110|125|150|160|175|180|200|220|250|300|310|350|390|400|401|411|440|450|500|650|660|750|765|800|850|900|1000|1100|1200|1250|1300)\b", model_name)
    if m:
        return f"{m.group(1)}cc"
    if "splendor" in model_name.lower() or "xl100" in model_name.lower():
        return "97.2cc"
    if "activa 6g" in model_name.lower() or "jupiter 110" in model_name.lower():
        return "109.5cc"
    if "scooty pep" in model_name.lower():
        return "87.8cc"
    if "unicorn" in model_name.lower():
        return "162.7cc"
    if "classic" in model_name.lower() or "bullet" in model_name.lower():
        return "349cc"
    return "125cc"


def _infer_segment_vt(segment: str) -> str:
    s = segment.lower()
    if "electric" in s or "vida" in s:
        return "Electric Two-Wheelers"
    if "scooter" in s:
        return "Scooters"
    return "Motorcycles"


def _matching_segments_for_part(part_name: str, top_cat: str) -> list[str]:
    low = f"{part_name} {top_cat}".lower()
    if "scooter" in low or "v-belt" in low:
        return ["Scooters"]
    if any(k in low for k in ("saddlebag", "jerry can", "bash plate", "adv", "knobby")):
        return ["Adventure", "Cruiser", "Roadster"]
    if any(k in low for k in ("fairing", "clip-on", "rearset", "paddock", "radial", "slip-on")):
        return ["Sports", "Supersport", "Naked", "Street"]
    return ["Commuter", "Sports", "Street", "Cruiser", "Adventure", "Scooters", "Electric"]


def seed_indian_catalog(*, fetch_images: bool = False) -> dict[str, int]:
    """Load all 23 brands, 223 models with segment, 10 categories & 142 sub-categories + starter parts."""
    payload = json.loads(SEED_JSON_PATH.read_text(encoding="utf-8"))

    # Users & roles (admin, staff, customer)
    admin_user, _ = User.objects.get_or_create(
        phone="+919999999991",
        defaults={
            "email": "admin@aruljothi.in",
            "whatsapp_number": "+919999999991",
            "name": "Arul Jothi Owner",
            "role": UserRole.SHOPKEEPER,
            "is_staff": True,
            "is_superuser": True,
        },
    )
    if not admin_user.check_password("ArulJothi@2026"):
        admin_user.set_password("ArulJothi@2026")
        admin_user.save(update_fields=["password"])

    gmail_admin = User.objects.filter(email__iexact="admin@gmail.com").first()
    if gmail_admin is None:
        gmail_admin, _ = User.objects.get_or_create(
            phone="+919999999990",
            defaults={
                "email": "admin@gmail.com",
                "whatsapp_number": "+919999999990",
                "name": "Arul Jothi Admin",
                "role": UserRole.SHOPKEEPER,
                "is_staff": True,
                "is_superuser": True,
            },
        )
        if not gmail_admin.email:
            gmail_admin.email = "admin@gmail.com"
            gmail_admin.save(update_fields=["email"])
    else:
        if gmail_admin.role != UserRole.SHOPKEEPER or not gmail_admin.is_staff or not gmail_admin.is_superuser:
            gmail_admin.role = UserRole.SHOPKEEPER
            gmail_admin.is_staff = True
            gmail_admin.is_superuser = True
            gmail_admin.save(update_fields=["role", "is_staff", "is_superuser"])
    if not gmail_admin.check_password("admin123"):
        gmail_admin.set_password("admin123")
        gmail_admin.save(update_fields=["password"])

    staff_user, _ = User.objects.get_or_create(
        phone="+919999999992",
        defaults={
            "email": "staff@aruljothi.in",
            "whatsapp_number": "+919999999992",
            "name": "Murugan Counter Staff",
            "role": UserRole.STAFF,
        },
    )
    if not staff_user.check_password("Staff@2026"):
        staff_user.set_password("Staff@2026")
        staff_user.save(update_fields=["password"])

    gmail_staff = User.objects.filter(email__iexact="staff@gmail.com").first()
    if gmail_staff is None:
        gmail_staff, _ = User.objects.get_or_create(
            phone="+919999999994",
            defaults={
                "email": "staff@gmail.com",
                "whatsapp_number": "+919999999994",
                "name": "Arul Jothi Staff",
                "role": UserRole.STAFF,
                "is_staff": True,
                "is_active": True,
            },
        )
        if not gmail_staff.email:
            gmail_staff.email = "staff@gmail.com"
            gmail_staff.save(update_fields=["email"])
    else:
        if gmail_staff.role != UserRole.STAFF or not gmail_staff.is_staff or not gmail_staff.is_active:
            gmail_staff.role = UserRole.STAFF
            gmail_staff.is_staff = True
            gmail_staff.is_active = True
            gmail_staff.save(update_fields=["role", "is_staff", "is_active"])
    if not gmail_staff.check_password("staff123"):
        gmail_staff.set_password("staff123")
        gmail_staff.save(update_fields=["password"])

    customer_user, _ = User.objects.get_or_create(
        phone="+919999999993",
        defaults={
            "email": "rider@aruljothi.in",
            "whatsapp_number": "+919999999993",
            "name": "Karthik Rider",
            "role": UserRole.CUSTOMER,
        },
    )
    if not customer_user.check_password("Customer@2026") or not customer_user.is_active:
        customer_user.set_password("Customer@2026")
        customer_user.is_active = True
        customer_user.save(update_fields=["password", "is_active"])
    CustomerProfile.objects.get_or_create(user=customer_user)
    if not Address.objects.filter(user=customer_user).exists():
        Address.objects.create(
            user=customer_user,
            label="Home",
            recipient_name="Karthik Rider",
            phone="+919999999993",
            line1="42 Gandhi Road, Velachery",
            line2="Near Vijayanagar Bus Stand",
            city="Chennai",
            state="Tamil Nadu",
            pincode="600042",
            is_default=True,
        )

    # Suppliers
    default_suppliers = [
        ("Madras Two-Wheeler OEM Hub", "Suresh Babu", "+919840011223", "33AABCM1234K1Z2", "GP Road, Chennai"),
        ("South India Lubes & Tyres", "Ramesh Nair", "+919840044556", "33AABCS5678L1Z9", "Ambattur, Chennai"),
        ("Sri Murugan Auto Electricals", "Velu", "+919840077889", "33AABCE9012M1Z4", "Pudupet, Chennai"),
    ]
    supplier_objs = []
    for sname, contact, sphone, gstin, addr in default_suppliers:
        sup, _ = Supplier.objects.get_or_create(
            name=sname,
            defaults={
                "contact_person": contact,
                "phone": sphone,
                "gstin": gstin,
                "address": addr,
            },
        )
        supplier_objs.append(sup)

    # VehicleTypes (2-wheelers only)
    vt_map: dict[str, VehicleType] = {}
    for idx, (vname, icon) in enumerate(
        [
            ("Motorcycles", "two_wheeler"),
            ("Scooters", "moped"),
            ("Electric Two-Wheelers", "electric_moped"),
        ],
        start=1,
    ):
        vt, _ = VehicleType.objects.update_or_create(
            name=vname,
            defaults={"slug": slugify(vname), "icon": icon, "sort_order": idx},
        )
        vt_map[vname] = vt

    # Brands & Models with segment (normalized slugs, batched for fast remote MySQL execution)
    brands_created_or_updated = 0
    existing_brands_by_slug = {b.slug: b for b in Brand.objects.all()}
    existing_brands_by_name = {b.name.strip().lower(): b for b in existing_brands_by_slug.values()}
    existing_models = {(m.brand_id, m.slug): m for m in VehicleModel.objects.all()}

    brand_map: dict[str, Brand] = {}
    models_to_create: list[VehicleModel] = []
    models_to_update: list[VehicleModel] = []
    model_segments_by_key: dict[tuple[int, str], str] = {}

    for b_idx, b_entry in enumerate(payload["brands"], start=1):
        raw_b_name = b_entry["name"]
        brand_slug, b_name = normalize_brand_key(raw_b_name)
        models_list = b_entry["models"]
        first_seg = models_list[0]["segment"] if models_list else "Commuter"
        vt_obj = vt_map[_infer_segment_vt(first_seg)]
        if any("Commuter" in m["segment"] or "Sports" in m["segment"] for m in models_list):
            vt_obj = vt_map["Motorcycles"]

        brand_obj = (
            existing_brands_by_slug.get(brand_slug)
            or existing_brands_by_slug.get(f"2w-{brand_slug}")
            or existing_brands_by_name.get(b_name.lower())
        )
        if brand_obj is None:
            brand_obj, _ = Brand.objects.get_or_create(
                slug=brand_slug,
                defaults={
                    "name": b_name,
                    "vehicle_type": vt_obj,
                    "sort_order": b_idx,
                    "is_active": True,
                },
            )
            existing_brands_by_slug[brand_slug] = brand_obj
            existing_brands_by_name[b_name.lower()] = brand_obj
        elif brand_obj.sort_order != b_idx or not brand_obj.is_active or brand_obj.slug != brand_slug or brand_obj.name != b_name:
            brand_obj.name = b_name
            brand_obj.slug = brand_slug
            brand_obj.sort_order = b_idx
            brand_obj.is_active = True
            brand_obj.save(update_fields=["name", "slug", "sort_order", "is_active"])
            existing_brands_by_slug[brand_slug] = brand_obj
        brand_map[raw_b_name] = brand_obj
        brand_map[b_name] = brand_obj
        brands_created_or_updated += 1

        for m_entry in models_list:
            m_name = m_entry["name"].strip()
            segment = m_entry["segment"]
            m_slug = normalize_model_key(m_name)
            cc = (m_entry.get("engine_cc") or "").strip() or _infer_engine_cc(m_name, segment)
            model_segments_by_key[(brand_obj.id, m_slug)] = segment
            existing_vm = existing_models.get((brand_obj.id, m_slug))
            if existing_vm is None:
                models_to_create.append(
                    VehicleModel(
                        brand=brand_obj,
                        slug=m_slug,
                        name=m_name,
                        segment=segment,
                        engine_cc=cc,
                        year_from=2018,
                        year_to=2026,
                        is_active=True,
                    )
                )
            elif (
                existing_vm.name != m_name
                or existing_vm.segment != segment
                or existing_vm.engine_cc != cc
                or not existing_vm.is_active
            ):
                existing_vm.name = m_name
                existing_vm.segment = segment
                existing_vm.engine_cc = cc
                existing_vm.is_active = True
                models_to_update.append(existing_vm)

    if models_to_create:
        VehicleModel.objects.bulk_create(models_to_create, batch_size=200, ignore_conflicts=True)
    if models_to_update:
        VehicleModel.objects.bulk_update(
            models_to_update,
            ["name", "segment", "engine_cc", "is_active"],
            batch_size=200,
        )

    brand_ids = [b.id for b in brand_map.values()]
    all_models_with_segment: list[tuple[VehicleModel, str]] = []
    for vm in VehicleModel.objects.filter(brand_id__in=brand_ids):
        key = (vm.brand_id, vm.slug)
        if key in model_segments_by_key:
            all_models_with_segment.append((vm, model_segments_by_key[key]))
    models_total = len(all_models_with_segment)

    # Batch-create missing VehicleVariant("Standard") rows
    all_model_ids = [vm.id for vm, _ in all_models_with_segment]
    existing_std_models = set(
        VehicleVariant.objects.filter(model_id__in=all_model_ids, name="Standard")
        .values_list("model_id", flat=True)
    )
    variants_to_create = []
    for vm, segment in all_models_with_segment:
        if vm.id not in existing_std_models:
            fuel = FuelType.EV if ("electric" in segment.lower() or "vida" in segment.lower()) else FuelType.PETROL
            variants_to_create.append(
                VehicleVariant(
                    model=vm,
                    name="Standard",
                    year_from=2018,
                    year_to=2026,
                    fuel_type=fuel,
                    engine_cc=vm.engine_cc,
                )
            )
    if variants_to_create:
        VehicleVariant.objects.bulk_create(variants_to_create, batch_size=200, ignore_conflicts=True)

    # 10 Main Categories & 142 Sub-categories (batched)
    main_cats_count = 0
    sub_cats_count = 0
    leaf_categories: list[tuple[PartCategory, str, str]] = []
    existing_cats = {c.slug: c for c in PartCategory.objects.all()}
    existing_roots_by_name = {
        normalize_category_key(c.name): c for c in existing_cats.values() if c.parent_id is None
    }
    existing_subs_by_key = {
        (c.parent_id, normalize_category_key(c.name)): c
        for c in existing_cats.values()
        if c.parent_id is not None
    }

    parent_cat_objs: dict[str, PartCategory] = {}
    for c_idx, cat_entry in enumerate(payload["categories"], start=1):
        top_name = cat_entry["name"]
        icon = CATEGORY_META.get(top_name, ("build", "A", Decimal("250.00"), Decimal("900.00"), "18.00", "8714"))[0]
        top_slug = normalize_category_key(top_name)
        parent_cat = existing_cats.get(top_slug) or existing_roots_by_name.get(top_slug)
        if parent_cat is None:
            parent_cat, _ = PartCategory.objects.get_or_create(
                slug=top_slug,
                defaults={
                    "name": top_name,
                    "parent": None,
                    "icon": icon,
                    "sort_order": c_idx,
                    "is_active": True,
                },
            )
            existing_cats[top_slug] = parent_cat
            existing_roots_by_name[top_slug] = parent_cat
        elif (
            parent_cat.name != top_name
            or parent_cat.parent_id is not None
            or parent_cat.icon != icon
            or parent_cat.sort_order != c_idx
            or not parent_cat.is_active
        ):
            parent_cat.name = top_name
            parent_cat.parent = None
            parent_cat.icon = icon
            parent_cat.sort_order = c_idx
            parent_cat.is_active = True
            parent_cat.save(update_fields=["name", "parent", "icon", "sort_order", "is_active"])
        parent_cat_objs[top_slug] = parent_cat
        main_cats_count += 1

    sub_to_create: list[PartCategory] = []
    sub_to_update: list[PartCategory] = []
    sub_meta_by_slug: dict[str, tuple[str, str]] = {}

    for cat_entry in payload["categories"]:
        top_name = cat_entry["name"]
        icon = CATEGORY_META.get(top_name, ("build", "A", Decimal("250.00"), Decimal("900.00"), "18.00", "8714"))[0]
        top_slug = normalize_category_key(top_name)
        parent_cat = parent_cat_objs[top_slug]
        sub_order = 1
        for grp in cat_entry["groups"]:
            grp_name = grp["name"]
            for item_name in grp["items"]:
                item_label = item_name[:80]
                item_key = normalize_category_key(item_label)
                existing_sub = existing_subs_by_key.get((parent_cat.id, item_key))
                item_slug = (
                    existing_sub.slug
                    if existing_sub is not None
                    else slugify(f"{parent_cat.slug}-{item_key}")[:98]
                )
                sub_meta_by_slug[item_slug] = (grp_name, top_name)
                if existing_sub is None:
                    existing_sub = existing_cats.get(item_slug)
                if existing_sub is None:
                    sub_to_create.append(
                        PartCategory(
                            slug=item_slug,
                            name=item_label,
                            parent=parent_cat,
                            icon=icon,
                            sort_order=sub_order,
                            is_active=True,
                        )
                    )
                    existing_subs_by_key[(parent_cat.id, item_key)] = sub_to_create[-1]
                elif (
                    existing_sub.name != item_label
                    or existing_sub.parent_id != parent_cat.id
                    or existing_sub.icon != icon
                    or existing_sub.sort_order != sub_order
                    or not existing_sub.is_active
                ):
                    existing_sub.name = item_label
                    existing_sub.parent = parent_cat
                    existing_sub.icon = icon
                    existing_sub.sort_order = sub_order
                    existing_sub.is_active = True
                    sub_to_update.append(existing_sub)
                sub_order += 1
                sub_cats_count += 1

    if sub_to_create:
        PartCategory.objects.bulk_create(sub_to_create, batch_size=200, ignore_conflicts=True)
    if sub_to_update:
        PartCategory.objects.bulk_update(
            sub_to_update,
            ["name", "parent", "icon", "sort_order", "is_active"],
            batch_size=200,
        )

    all_sub_by_key = {
        (c.parent_id, normalize_category_key(c.name)): c
        for c in PartCategory.objects.filter(parent__isnull=False)
    }
    for cat_entry in payload["categories"]:
        top_name = cat_entry["name"]
        top_slug = normalize_category_key(top_name)
        parent_cat = parent_cat_objs[top_slug]
        for grp in cat_entry["groups"]:
            grp_name = grp["name"]
            for item_name in grp["items"]:
                item_key = normalize_category_key(item_name[:80])
                sub_cat = all_sub_by_key.get((parent_cat.id, item_key))
                if sub_cat is not None:
                    leaf_categories.append((sub_cat, grp_name, top_name))

    # Pre-index models by broad segment tokens for rapid M2M assignment
    segment_buckets: dict[str, list[VehicleModel]] = {}
    for vm, seg in all_models_with_segment:
        for token in ("Commuter", "Sports", "Street", "Cruiser", "Adventure", "Scooters", "Electric"):
            if token.lower() in seg.lower():
                segment_buckets.setdefault(token, []).append(vm)
    all_model_objs = [vm for vm, _ in all_models_with_segment]

    # Starter products: 2 items per leaf sub-category (auto shelf/rack/bin, sample prices, is_demo=True)
    starter_parts_created = 0
    rack_counter = 1
    cat_by_name = {c.name.lower(): c for c in PartCategory.objects.all()}

    # First ensure curated PARTS_SEED exist cleanly for backward test/UI compatibility
    first_leaf = leaf_categories[0][0]
    ev_variants = list(VehicleVariant.objects.filter(fuel_type=FuelType.EV)[:5])
    for idx, row in enumerate(PARTS_SEED):
        (
            sku,
            part_no,
            name,
            cat_name,
            p_brand,
            price,
            mrp,
            gst,
            stock,
            low_thresh,
            shelf_no,
            rack_no,
            bin_no,
            featured,
            compat_brands,
            specs,
            variants,
        ) = row
        cat_obj = cat_by_name.get(cat_name.lower()) or first_leaf
        cost = (price * Decimal("0.72")).quantize(Decimal("1.00"))
        part_obj, created = Part.objects.update_or_create(
            sku=sku,
            defaults={
                "category": cat_obj,
                "brand_name": p_brand,
                "name": name,
                "part_number": part_no,
                "oem_number": part_no,
                "barcode": f"8904000{idx + 1:05d}"[:13],
                "price": price,
                "mrp": mrp,
                "cost_price": cost,
                "gst_rate": gst,
                "stock": stock,
                "low_stock_threshold": low_thresh,
                "reorder_level": low_thresh,
                "availability": (
                    PartAvailability.OUT_OF_STOCK if stock == 0 else PartAvailability.IN_STOCK
                ),
                "shelf_no": shelf_no,
                "rack_no": rack_no,
                "bin_no": bin_no,
                "warehouse_notes": f"Compatible: {', '.join(compat_brands[:3])}",
                "supplier": supplier_objs[idx % len(supplier_objs)],
                "last_purchased_at": timezone.now() - timedelta(days=10 + (idx % 20)),
                "last_sold_at": timezone.now() - timedelta(days=idx % 15)
                if stock > 0
                else timezone.now() - timedelta(days=110),
                "is_featured": featured,
                "is_demo": True,
                "description": f"{name} for Indian two-wheelers. Sample price — verify before selling.",
                "specs": {
                    **specs,
                    "price_note": "Sample price - verify before selling",
                },
            },
        )
        for v_label, v_price, v_stock in variants:
            v_sku = f"{sku}-{slugify(v_label)[:8].upper()}"
            PartVariant.objects.get_or_create(
                sku=v_sku,
                defaults={
                    "part": part_obj,
                    "label": v_label,
                    "price": v_price,
                    "stock": v_stock,
                },
            )
        if not part_obj.compatible_models.exists():
            matched_qs = VehicleModel.objects.filter(brand__name__in=compat_brands)[:45]
            matched_list = list(matched_qs) or all_model_objs[:30]
            part_obj.compatible_models.set(matched_list)
            var_list = list(
                VehicleVariant.objects.filter(model_id__in=[m.id for m in matched_list[:10]])
            )
            if any(b in ("Ola Electric", "Ather Energy", "Revolt & EV") for b in compat_brands):
                var_list = list({v.id: v for v in (var_list + ev_variants)}.values())
            PartCompatibility.objects.bulk_create(
                [PartCompatibility(part=part_obj, variant=v) for v in var_list],
                ignore_conflicts=True,
            )
        if created and part_obj.stock > 0:
            StockMovement.objects.create(
                part=part_obj,
                qty_change=part_obj.stock,
                stock_before=0,
                stock_after=part_obj.stock,
                reason=StockMovementReason.PURCHASE,
                reference_id=f"SEED-{part_obj.sku}",
                note="Starter seed stock",
                actor=admin_user,
            )

    # Generate 2 starter products per leaf sub-category (if not already present) using batched DB operations
    existing_parts_by_sku = {p.sku: p for p in Part.objects.all()}
    ThroughModel = Part.compatible_models.through
    parts_with_models = set(ThroughModel.objects.values_list("part_id", flat=True))
    variant_ids_by_model: dict[int, list[int]] = {}
    for vv_id, vm_id in VehicleVariant.objects.values_list("id", "model_id"):
        variant_ids_by_model.setdefault(vm_id, []).append(vv_id)

    pending_new_parts: list[Part] = []
    pending_fitments_by_sku: dict[str, list[VehicleModel]] = {}

    for l_idx, (sub_cat, grp_name, top_name) in enumerate(leaf_categories, start=1):
        _, shelf_prefix, min_p, max_p, gst_rate, hsn_code = CATEGORY_META.get(
            top_name,
            ("build", "A", Decimal("250.00"), Decimal("1100.00"), "18.00", "8714"),
        )
        brand_choices = PART_BRANDS_BY_TOP.get(top_name, ["Arul Jothi OEM", "Bosch"])
        shelf_num = ((l_idx - 1) % 24) + 1
        rack_num = ((l_idx - 1) % 20) + 1
        bin_num = ((l_idx - 1) % 16) + 1

        seg_tokens = _matching_segments_for_part(sub_cat.name, top_name)
        fit_models: list[VehicleModel] = []
        for tk in seg_tokens:
            fit_models.extend(segment_buckets.get(tk, []))
        fit_models = list({m.id: m for m in fit_models}.values())[:35] or all_model_objs[:25]

        for variant_i in range(2):
            p_brand = brand_choices[(l_idx + variant_i) % len(brand_choices)]
            sku = f"AJ-{shelf_prefix}{l_idx:03d}-{variant_i + 1}"
            existing_part = existing_parts_by_sku.get(sku)
            if existing_part is not None:
                if existing_part.id not in parts_with_models:
                    pending_fitments_by_sku[sku] = fit_models
                continue

            part_no = f"{slugify(p_brand)[:4].upper()}-{shelf_prefix}{l_idx:03d}-{variant_i + 1}"
            barcode = f"8904{l_idx:04d}{variant_i + 1:04d}"[:13]
            mrp = (min_p + Decimal((l_idx * 37 + variant_i * 180) % int(max_p - min_p))).quantize(Decimal("1.00"))
            sell = (mrp * Decimal("0.88")).quantize(Decimal("1.00"))
            cost = (sell * Decimal("0.72")).quantize(Decimal("1.00"))
            stock_val = 0 if (l_idx % 19 == 0 and variant_i == 1) else (3 if l_idx % 11 == 0 else (12 + (l_idx % 20)))
            tier_label = "Pro Grade" if variant_i == 1 else "OEM Standard"

            pending_new_parts.append(
                Part(
                    sku=sku,
                    category=sub_cat,
                    brand_name=p_brand,
                    name=f"{p_brand} {sub_cat.name} ({tier_label})"[:158],
                    part_number=part_no,
                    oem_number=part_no,
                    barcode=barcode,
                    price=sell,
                    mrp=mrp,
                    cost_price=cost,
                    gst_rate=Decimal(gst_rate),
                    hsn_code=hsn_code,
                    stock=stock_val,
                    low_stock_threshold=5,
                    reorder_level=6,
                    availability=(
                        PartAvailability.OUT_OF_STOCK if stock_val == 0 else PartAvailability.IN_STOCK
                    ),
                    shelf_no=f"{shelf_prefix}-{shelf_num:02d}",
                    rack_no=f"R-{rack_num:02d}",
                    bin_no=f"{bin_num + variant_i:02d}",
                    warehouse_notes=f"{top_name} · {grp_name}",
                    supplier=supplier_objs[(l_idx + variant_i) % len(supplier_objs)],
                    last_purchased_at=timezone.now() - timedelta(days=5 + (l_idx % 25)),
                    last_sold_at=(
                        timezone.now() - timedelta(days=105)
                        if (l_idx % 17 == 0 and variant_i == 1)
                        else timezone.now() - timedelta(days=l_idx % 20)
                    ),
                    is_featured=l_idx <= 10 and variant_i == 0,
                    is_demo=True,
                    description=f"{p_brand} {sub_cat.name} ({tier_label}) for two-wheelers. Sample price — verify MRP & GST before retail billing.",
                    specs={
                        "Group": grp_name,
                        "Category": top_name,
                        "Grade": tier_label,
                        "Warranty": "6 Months",
                        "Price Note": "Sample price, edit before selling",
                    },
                )
            )
            pending_fitments_by_sku[sku] = fit_models
        rack_counter += 1

    if pending_new_parts:
        Part.objects.bulk_create(pending_new_parts, batch_size=200, ignore_conflicts=True)
        starter_parts_created += len(pending_new_parts)
        for p in Part.objects.filter(sku__in=[np.sku for np in pending_new_parts]):
            existing_parts_by_sku[p.sku] = p

    if pending_fitments_by_sku:
        through_batch = []
        compat_batch = []
        for sku, models_for_part in pending_fitments_by_sku.items():
            p_obj = existing_parts_by_sku.get(sku)
            if p_obj is None:
                continue
            for m_obj in models_for_part:
                through_batch.append(ThroughModel(part_id=p_obj.id, vehiclemodel_id=m_obj.id))
            for m_obj in models_for_part[:6]:
                for vv_id in variant_ids_by_model.get(m_obj.id, []):
                    compat_batch.append(PartCompatibility(part_id=p_obj.id, variant_id=vv_id))
        if through_batch:
            ThroughModel.objects.bulk_create(through_batch, batch_size=500, ignore_conflicts=True)
        if compat_batch:
            PartCompatibility.objects.bulk_create(compat_batch, batch_size=500, ignore_conflicts=True)

    # Ensure banners, coupons, CMS, ShopSettings, sample UpcomingStock, sample PartRequest & Review
    banner_images = [
        "/media/banners/banner_genuine.webp",
        "/media/banners/banner_brakes.webp",
        "/media/banners/banner_pickup.webp",
    ]
    # Remove legacy placeholder banners containing old fake % discount copy
    Banner.objects.filter(title="COMPLETE SERVICE KITS").delete()
    for b_idx, (title, subtitle, ltype, lval, _accent) in enumerate(BANNERS_SEED, start=1):
        img_path = banner_images[(b_idx - 1) % len(banner_images)]
        ends_at = timezone.now() + timedelta(days=16) if "GRAND OPENING" in title else None
        banner_obj, created = Banner.objects.get_or_create(
            title=title,
            defaults={
                "subtitle": subtitle,
                "image_url": img_path,
                "link_type": ltype,
                "link_value": lval,
                "starts_at": timezone.now() if "GRAND OPENING" in title else None,
                "ends_at": ends_at,
                "sort_order": b_idx,
                "is_active": True,
            },
        )
        if not banner_obj.image_url:
            banner_obj.image_url = img_path
            banner_obj.save(update_fields=["image_url"])
    for code, dtype, val, min_amt, max_disc in COUPONS_SEED:
        Coupon.objects.get_or_create(
            code=code,
            defaults={
                "discount_type": dtype,
                "value": val,
                "min_amount": min_amt,
                "max_discount": max_disc,
                "usage_limit": 200,
                "is_active": True,
            },
        )
    for slug, title, content in CMS_SEED:
        page, created = CMSPage.objects.get_or_create(
            slug=slug,
            defaults={"title": title, "content": content},
        )
        if not created and ("Chennai" in page.content or "Arul Jothi" in page.content):
            page.title = title
            page.content = content
            page.save(update_fields=["title", "content", "updated_at"])

    shop, created = ShopSettings.objects.get_or_create(
        id=1,
        defaults={
            "name": "Aruljothi Auto Spares",
            "tamil_name": "அருள் ஜோதி ஆட்டோ ஸ்பேர்ஸ்",
            "tagline": "All Bike Spare Parts Under One Roof",
            "slogan": "Ride Safe... Ride Better...",
            "tamil_slogan": "உங்கள் நம்பிக்கையான ஆட்டோ ஸ்பேர் பார்ட்னர்!",
            "address": "Opposite SK Jewellery, 49, TVR Road, Lakshmangudi",
            "tamil_address": "SK Jewellery எதிரில், 49, TVR Road, லட்சுமாங்குடி",
            "phone": "7708805630",
            "whatsapp": "8056992976",
            "email": "",
            "gstin": "",
            "hours": "",
            "stocked_brands": "Royal Enfield, Honda, Bajaj, TVS, Yamaha, KTM",
            "delivery_fee": Decimal("49.00"),
            "free_delivery_above": Decimal("999.00"),
            "social_links": {
                "opening_date": "15.12.2026",
                "opening_time": "10:45 AM to 11:45 AM",
                "town_city": "Lakshmangudi",
            },
        },
    )
    if not created and (shop.name == "Arul Jothi" or "Chennai" in shop.address):
        shop.name = "Aruljothi Auto Spares"
        shop.tamil_name = "அருள் ஜோதி ஆட்டோ ஸ்பேர்ஸ்"
        shop.tagline = "All Bike Spare Parts Under One Roof"
        shop.slogan = "Ride Safe... Ride Better..."
        shop.tamil_slogan = "உங்கள் நம்பிக்கையான ஆட்டோ ஸ்பேர் பார்ட்னர்!"
        shop.address = "Opposite SK Jewellery, 49, TVR Road, Lakshmangudi"
        shop.tamil_address = "SK Jewellery எதிரில், 49, TVR Road, லட்சுமாங்குடி"
        shop.phone = "7708805630"
        shop.whatsapp = "8056992976"
        shop.email = ""
        shop.gstin = ""
        shop.hours = ""
        shop.stocked_brands = "Royal Enfield, Honda, Bajaj, TVS, Yamaha, KTM"
        shop.social_links = {
            **(shop.social_links or {}),
            "opening_date": "15.12.2026",
            "opening_time": "10:45 AM to 11:45 AM",
            "town_city": "Lakshmangudi",
        }
        shop.save()

    sample_low = Part.objects.filter(stock__lte=5).first()
    if sample_low and not UpcomingStock.objects.exists():
        UpcomingStock.objects.create(
            part=sample_low,
            expected_qty=20,
            expected_date=(timezone.now() + timedelta(days=3)).date(),
            supplier_name=supplier_objs[0].name,
            notes="Scheduled restock from Chennai hub",
        )

    if not PartRequest.objects.exists():
        PartRequest.objects.create(
            query_text="Triumph Speed 400 Sump Guard",
            requested_by=staff_user,
            customer_phone="+919999999993",
            request_count=2,
            note="Customer enquired at counter",
        )

    first_part = Part.objects.first()
    if first_part and not Review.objects.filter(part=first_part, user=customer_user).exists():
        Review.objects.create(
            part=first_part,
            user=customer_user,
            rating=5,
            comment="Genuine OEM fitment and quick pickup at Arul Jothi counter.",
        )

    from apps.billing.models import Invoice, Payment
    from apps.billing.services import compute_item_gst, split_gst_taxes
    from apps.notifications.models import Notification
    from apps.orders.models import (
        Cart,
        FulfillmentType,
        Order,
        OrderItem,
        OrderSource,
        OrderStatus,
        PaymentStatus,
    )

    if first_part and not Order.objects.exists():
        second_part = Part.objects.exclude(id=first_part.id).first() or first_part
        taxable1, tax1, line1 = compute_item_gst(
            unit_price=first_part.price,
            quantity=1,
            gst_rate=first_part.gst_rate,
        )
        taxable2, tax2, line2 = compute_item_gst(
            unit_price=second_part.price,
            quantity=2,
            gst_rate=second_part.gst_rate,
        )
        cgst, sgst, igst = split_gst_taxes(total_tax=tax1 + tax2, customer_state_code="33")
        order = Order.objects.create(
            order_number="AJ-ORD-2026-000101",
            source=OrderSource.APP,
            customer=customer_user,
            customer_name=customer_user.name,
            customer_phone=customer_user.phone,
            whatsapp_number=customer_user.whatsapp_number or customer_user.phone,
            fulfillment_type=FulfillmentType.DELIVERY,
            status=OrderStatus.DELIVERED,
            subtotal=taxable1 + taxable2,
            delivery_fee=Decimal("0.00"),
            discount_amount=Decimal("0.00"),
            cgst_amount=cgst,
            sgst_amount=sgst,
            igst_amount=igst,
            total_amount=line1 + line2,
            payment_status=PaymentStatus.PAID,
            address_snapshot={
                "label": "Home",
                "line1": "42 Gandhi Road, Velachery",
                "city": "Chennai",
                "pincode": "600042",
            },
        )
        OrderItem.objects.create(
            order=order,
            part=first_part,
            part_name_snapshot=first_part.name,
            sku_snapshot=first_part.sku,
            hsn_snapshot=first_part.hsn_code,
            quantity=1,
            unit_price=first_part.price,
            gst_rate=first_part.gst_rate,
            tax_amount=tax1,
            line_total=line1,
        )
        OrderItem.objects.create(
            order=order,
            part=second_part,
            part_name_snapshot=second_part.name,
            sku_snapshot=second_part.sku,
            hsn_snapshot=second_part.hsn_code,
            quantity=2,
            unit_price=second_part.price,
            gst_rate=second_part.gst_rate,
            tax_amount=tax2,
            line_total=line2,
        )
        Invoice.objects.create(
            order=order,
            invoice_number="AJ-2026-000101",
            whatsapp_status="sent",
            sent_at=timezone.now(),
        )
        Payment.objects.create(
            order=order,
            provider="razorpay",
            method="upi",
            amount=order.total_amount,
            status="paid",
            transaction_id="pay_AJDemoUPI001",
        )
        Notification.objects.get_or_create(
            user=customer_user,
            title="Welcome to Arul Jothi",
            defaults={
                "type": "system",
                "body": "Genuine two-wheeler spares & accessories ready for your Hero Splendor Plus.",
            },
        )

    Cart.objects.get_or_create(user=customer_user)

    # Fetch real images (remote Wikimedia/Pexels/Unsplash or offline WebP/PNG fallback)
    from apps.catalog.services.image_fetcher import fetch_images_for_catalog

    img_stats = fetch_images_for_catalog(allow_remote=fetch_images, force=False)

    return {
        "brands": brands_created_or_updated,
        "models": models_total,
        "categories": main_cats_count,
        "subcategories": sub_cats_count,
        "parts_created": starter_parts_created,
        "parts_total": Part.objects.count(),
        **img_stats,
    }
