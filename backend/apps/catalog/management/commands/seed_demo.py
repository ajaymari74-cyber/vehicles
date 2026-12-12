"""Seed complete Arul Jothi two-wheeler catalog, inventory, roles, banners, coupons, CMS, and studio images."""
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from apps.accounts.models import Address, CustomerProfile, User, UserRole
from apps.billing.models import Invoice, Payment
from apps.billing.services import compute_item_gst, split_gst_taxes
from apps.catalog.management.commands._catalog_seed_data import (
    BANNERS_SEED,
    BIKE_BRANDS,
    CATEGORIES_TREE,
    CMS_SEED,
    COUPONS_SEED,
    PARTS_SEED,
    VEHICLE_TYPES,
    upcoming_defaults,
)
from apps.catalog.management.commands._image_gen import (
    ensure_banner_image_file,
    ensure_brand_logo_file,
    ensure_part_image_file,
    ensure_vehicle_image_file,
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
    PartImage,
    PartVariant,
    Review,
    ShopSettings,
    UpcomingStock,
    VehicleModel,
    VehicleType,
    VehicleVariant,
)
from apps.inventory.models import (
    PurchaseOrder,
    PurchaseOrderItem,
    StockMovement,
    Supplier,
)
from apps.notifications.models import Notification
from apps.orders.models import (
    Cart,
    CartItem,
    FulfillmentType,
    GarageVehicle,
    Order,
    OrderItem,
    OrderSource,
    OrderStatus,
    PaymentStatus,
    WishlistItem,
)


class Command(BaseCommand):
    help = "Seed complete Arul Jothi two-wheeler spare parts & accessories catalog with local media assets."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--reset-cars",
            action="store_true",
            default=True,
            help="Remove non-two-wheeler legacy demo vehicle types and car parts before seeding bikes.",
        )

    @transaction.atomic
    def handle(self, *args, **options) -> None:
        self.stdout.write("Seeding Arul Jothi two-wheeler database...")

        if options.get("reset_cars", True):
            # Remove legacy non-two-wheeler demo parts/vehicles safely
            non_bike_types = VehicleType.objects.exclude(
                name__in=[vt[0] for vt in VEHICLE_TYPES]
            )
            if non_bike_types.exists():
                OrderItem.objects.all().delete()
                CartItem.objects.all().delete()
                Payment.objects.all().delete()
                Invoice.objects.all().delete()
                Order.objects.all().delete()
                GarageVehicle.objects.all().delete()
                WishlistItem.objects.all().delete()
                PurchaseOrderItem.objects.all().delete()
                PurchaseOrder.objects.all().delete()
                StockMovement.objects.all().delete()
                PartCompatibility.objects.all().delete()
                PartVariant.objects.all().delete()
                PartImage.objects.all().delete()
                UpcomingStock.objects.all().delete()
                Part.objects.all().delete()
                PartCategory.objects.all().delete()
                non_bike_types.delete()

        # 1. Users & Addresses (prompt defaults + existing demo logins preserved)
        admin_user, _ = User.objects.update_or_create(
            phone="+919999999991",
            defaults={
                "whatsapp_number": "+919999999991",
                "email": "admin@aruljothi.in",
                "name": "Arul Jothi (Owner)",
                "role": UserRole.SHOPKEEPER,
                "is_staff": True,
                "is_superuser": True,
                "is_active": True,
            },
        )
        admin_user.set_password("ArulJothi@2026")
        admin_user.save()

        # Preserve compatibility test account
        compat_admin, _ = User.objects.get_or_create(
            phone="+919876543210",
            defaults={
                "whatsapp_number": "+919876543210",
                "email": "admin@motospare.in",
                "name": "Rajesh (Owner)",
                "role": UserRole.SHOPKEEPER,
                "is_staff": True,
                "is_superuser": True,
            },
        )
        compat_admin.set_password("MotoSpare@2026")
        compat_admin.save()

        staff_user, _ = User.objects.update_or_create(
            phone="+919999999992",
            defaults={
                "whatsapp_number": "+919999999992",
                "email": "staff@aruljothi.in",
                "name": "Karthik (Shopkeeper)",
                "role": UserRole.STAFF,
                "is_active": True,
            },
        )
        staff_user.set_password("Staff@2026")
        staff_user.save()

        compat_staff, _ = User.objects.get_or_create(
            phone="+919876543211",
            defaults={
                "whatsapp_number": "+919876543211",
                "email": "staff@motospare.in",
                "name": "Senthil (Staff)",
                "role": UserRole.STAFF,
            },
        )
        compat_staff.set_password("Staff@2026")
        compat_staff.save()

        customer_specs = [
            ("+919999999993", "arun.rider@aruljothi.in", "Arun Kumar", "Customer@2026", "42 Mount Road, Guindy", "Chennai", "Tamil Nadu", "600032"),
            ("+919876543212", "rider@motospare.in", "Praveen Raj", "Customer@2026", "18 Velachery Main Rd", "Chennai", "Tamil Nadu", "600042"),
            ("+919840445566", "karthik.garage@example.com", "Karthik Two-Wheeler Works", "Customer@2026", "77 GST Road", "Chennai", "Tamil Nadu", "600044"),
        ]
        customers: list[User] = []
        for phone, email, name, pwd, l1, city, state, pin in customer_specs:
            cust, created = User.objects.get_or_create(
                phone=phone,
                defaults={
                    "whatsapp_number": phone,
                    "email": email,
                    "name": name,
                    "role": UserRole.CUSTOMER,
                },
            )
            if created:
                cust.set_password(pwd)
                cust.save()
            elif not cust.whatsapp_number:
                cust.whatsapp_number = phone
                cust.save(update_fields=["whatsapp_number"])
            CustomerProfile.objects.get_or_create(user=cust)
            Address.objects.get_or_create(
                user=cust,
                label="Home",
                defaults={
                    "recipient_name": name,
                    "phone": phone,
                    "line1": l1,
                    "line2": "",
                    "city": city,
                    "state": state,
                    "pincode": pin,
                    "is_default": True,
                },
            )
            customers.append(cust)

        main_customer = customers[0]

        # 2. Vehicle Types, Brands, Bike Models & Variants
        vtypes: dict[str, VehicleType] = {}
        for name, slug, icon, order in VEHICLE_TYPES:
            vt, _ = VehicleType.objects.update_or_create(
                slug=slug,
                defaults={"name": name, "icon": icon, "sort_order": order},
            )
            vtypes[name] = vt

        brand_objs: dict[str, Brand] = {}
        existing_models = {
            (m.brand_id, m.slug): m for m in VehicleModel.objects.all()
        }
        models_to_create: list[VehicleModel] = []
        pending_variant_specs: list[tuple[Brand, str, str, int, int, str]] = []

        for brand_name, vt_name, sort_order, models_list in BIKE_BRANDS:
            b_slug = slugify(brand_name)
            logo_rel = ensure_brand_logo_file(slug=b_slug, brand_name=brand_name)
            brand, _ = Brand.objects.update_or_create(
                vehicle_type=vtypes[vt_name],
                name=brand_name,
                defaults={
                    "slug": f"{vtypes[vt_name].slug}-{b_slug}",
                    "logo_url": logo_rel,
                    "sort_order": sort_order,
                    "is_active": True,
                },
            )
            brand_objs[brand_name] = brand
            for model_name, cc, y_from, y_to, segment in models_list:
                m_slug_global = slugify(f"{b_slug}-{model_name}")
                m_slug = slugify(model_name)
                img_rel = ensure_vehicle_image_file(
                    slug=m_slug_global,
                    brand_name=brand_name,
                    model_name=model_name,
                    segment=segment,
                )
                fuel = FuelType.EV if vt_name == "EV Two-Wheeler" or segment == "EV" else FuelType.PETROL
                pending_variant_specs.append((brand, m_slug, cc, y_from, y_to, fuel))
                if (brand.id, m_slug) not in existing_models:
                    models_to_create.append(
                        VehicleModel(
                            brand=brand,
                            name=model_name,
                            slug=m_slug,
                            engine_cc=cc,
                            year_from=y_from,
                            year_to=y_to,
                            image_url=img_rel,
                            is_active=True,
                        )
                    )

        if models_to_create:
            VehicleModel.objects.bulk_create(models_to_create, ignore_conflicts=True)

        models_map = {(m.brand_id, m.slug): m for m in VehicleModel.objects.all()}
        existing_variants = {
            (v.model_id, v.name): v for v in VehicleVariant.objects.all()
        }
        variants_to_create: list[VehicleVariant] = []
        for brand, m_slug, cc, y_from, y_to, fuel in pending_variant_specs:
            model_obj = models_map[(brand.id, m_slug)]
            v_name = f"{cc} ({y_from}-{y_to})"
            if (model_obj.id, v_name) not in existing_variants:
                variants_to_create.append(
                    VehicleVariant(
                        model=model_obj,
                        name=v_name,
                        year_from=y_from,
                        year_to=y_to,
                        fuel_type=fuel,
                        engine_cc=cc,
                    )
                )
        if variants_to_create:
            VehicleVariant.objects.bulk_create(variants_to_create, ignore_conflicts=True)

        brand_variants: dict[str, list[VehicleVariant]] = {b: [] for b in brand_objs}
        brand_id_to_name = {b.id: name for name, b in brand_objs.items()}
        for v in VehicleVariant.objects.select_related("model").order_by("id"):
            bname = brand_id_to_name.get(v.model.brand_id)
            if bname:
                brand_variants[bname].append(v)

        # Save primary bike (Hero Splendor Plus) to primary demo customer garage
        splendor_variant = brand_variants["Hero MotoCorp"][0]
        GarageVehicle.objects.get_or_create(
            user=main_customer,
            variant=splendor_variant,
            defaults={"nickname": "My Daily Ride", "is_primary": True},
        )

        # 3. Categories & Sub-Categories (batch create/update)
        existing_cats = {c.slug: c for c in PartCategory.objects.all()}
        parent_to_create: list[PartCategory] = []
        for p_name, p_icon, p_order, _ in CATEGORIES_TREE:
            p_slug = slugify(p_name)
            if p_slug not in existing_cats:
                parent_to_create.append(
                    PartCategory(name=p_name, slug=p_slug, icon=p_icon, sort_order=p_order, is_active=True)
                )
        if parent_to_create:
            PartCategory.objects.bulk_create(parent_to_create, ignore_conflicts=True)

        existing_cats = {c.slug: c for c in PartCategory.objects.all()}
        sub_to_create: list[PartCategory] = []
        sub_order = 100
        for p_name, p_icon, _, sub_names in CATEGORIES_TREE:
            parent_cat = existing_cats[slugify(p_name)]
            for s_name in sub_names:
                sub_order += 1
                s_slug = slugify(f"{p_name}-{s_name}")
                if s_slug not in existing_cats:
                    sub_to_create.append(
                        PartCategory(
                            name=s_name,
                            slug=s_slug,
                            icon=p_icon,
                            sort_order=sub_order,
                            parent=parent_cat,
                            is_active=True,
                        )
                    )
        if sub_to_create:
            PartCategory.objects.bulk_create(sub_to_create, ignore_conflicts=True)

        cat_map: dict[str, PartCategory] = {
            c.name: c for c in PartCategory.objects.select_related("parent").all()
        }

        # 4. Parts (65+ genuine two-wheeler spares & accessories, bulk inserted)
        existing_parts = {p.sku: p for p in Part.objects.all()}
        parts_to_create: list[Part] = []
        default_cat = next(iter(cat_map.values()))
        for idx, row in enumerate(PARTS_SEED):
            (
                sku,
                part_no,
                name,
                cat_name,
                brand_name,
                price,
                mrp,
                gst,
                stock,
                threshold,
                shelf_no,
                rack_no,
                bin_no,
                is_featured,
                _compat_brands,
                specs,
                _variants_spec,
            ) = row
            if sku in existing_parts:
                continue
            category = cat_map.get(cat_name, default_cat)
            availability = PartAvailability.IN_STOCK if stock > 0 else PartAvailability.OUT_OF_STOCK
            parts_to_create.append(
                Part(
                    category=category,
                    brand_name=brand_name,
                    name=name,
                    sku=sku,
                    part_number=part_no,
                    oem_number=part_no,
                    barcode=f"8907700{idx + 100:05d}",
                    description=f"Genuine {brand_name} {name} with verified fitment, workshop warranty, and GST invoice support from Arul Jothi.",
                    specs=specs,
                    price=price,
                    mrp=mrp,
                    cost_price=(price * Decimal("0.74")).quantize(Decimal("0.01")),
                    gst_rate=gst,
                    hsn_code="8714",
                    stock=stock,
                    low_stock_threshold=threshold,
                    warranty_months=6,
                    availability=availability,
                    shelf_no=shelf_no,
                    rack_no=rack_no,
                    bin_no=bin_no,
                    warehouse_notes=f"Aisle {shelf_no[0]} • Shelf {shelf_no} • Rack {rack_no}",
                    is_featured=is_featured,
                    is_active=True,
                )
            )
        if parts_to_create:
            Part.objects.bulk_create(parts_to_create, ignore_conflicts=True)

        parts_by_sku: dict[str, Part] = {
            p.sku: p for p in Part.objects.select_related("category", "category__parent").all()
        }
        existing_primary_part_ids = set(
            PartImage.objects.filter(is_primary=True).values_list("part_id", flat=True)
        )
        existing_compats = set(
            PartCompatibility.objects.values_list("part_id", "variant_id")
        )
        existing_variant_skus = set(PartVariant.objects.values_list("sku", flat=True))

        imgs_to_create: list[PartImage] = []
        compats_to_create: list[PartCompatibility] = []
        pvars_to_create: list[PartVariant] = []

        for row in PARTS_SEED:
            sku, _, name, _, brand_name, *_, compat_brands, _, variants_spec = row
            part = parts_by_sku[sku]
            top_cat_name = part.category.parent.name if part.category.parent else part.category.name
            img_rel = ensure_part_image_file(
                sku=sku,
                name=name,
                category_name=top_cat_name,
                brand_name=brand_name,
            )
            if part.id not in existing_primary_part_ids:
                imgs_to_create.append(
                    PartImage(part=part, image_url=img_rel, is_primary=True, sort_order=0)
                )
            for cb in compat_brands:
                for var in brand_variants.get(cb, [])[:6]:
                    if (part.id, var.id) not in existing_compats:
                        existing_compats.add((part.id, var.id))
                        compats_to_create.append(PartCompatibility(part=part, variant=var))
            for v_label, v_price, v_stock in variants_spec:
                v_sku = f"{sku}-{slugify(v_label)[:12]}".upper()
                if v_sku not in existing_variant_skus:
                    existing_variant_skus.add(v_sku)
                    pvars_to_create.append(
                        PartVariant(
                            part=part,
                            label=v_label,
                            sku=v_sku,
                            price=v_price,
                            stock=v_stock,
                            image_url=img_rel,
                        )
                    )

        if imgs_to_create:
            PartImage.objects.bulk_create(imgs_to_create, ignore_conflicts=True)
        if compats_to_create:
            PartCompatibility.objects.bulk_create(compats_to_create, ignore_conflicts=True)
        if pvars_to_create:
            PartVariant.objects.bulk_create(pvars_to_create, ignore_conflicts=True)

        # 5. Upcoming Stock, Banners, Coupons, CMS Pages, ShopSettings
        today = timezone.localdate()
        for sku, qty, exp_date, supplier_name, notes in upcoming_defaults(today):
            part = parts_by_sku.get(sku)
            if part:
                UpcomingStock.objects.get_or_create(
                    part=part,
                    expected_date=exp_date,
                    defaults={
                        "expected_qty": qty,
                        "supplier_name": supplier_name,
                        "notes": notes,
                    },
                )

        for idx, (title, subtitle, link_type, link_val, accent) in enumerate(BANNERS_SEED):
            b_img = ensure_banner_image_file(
                slug=f"banner-{idx + 1}",
                title=title,
                subtitle=subtitle,
                accent=accent,
            )
            Banner.objects.update_or_create(
                sort_order=idx + 1,
                defaults={
                    "title": title,
                    "subtitle": subtitle,
                    "image_url": b_img,
                    "link_type": link_type,
                    "link_value": link_val,
                    "is_active": True,
                },
            )

        for code, d_type, val, min_amt, max_disc in COUPONS_SEED:
            Coupon.objects.update_or_create(
                code=code,
                defaults={
                    "discount_type": d_type,
                    "value": val,
                    "min_amount": min_amt,
                    "max_discount": max_disc,
                    "expires_at": timezone.now() + timedelta(days=90),
                    "is_active": True,
                },
            )

        for slug, title, content in CMS_SEED:
            CMSPage.objects.update_or_create(
                slug=slug,
                defaults={"title": title, "content": content},
            )

        ShopSettings.objects.update_or_create(
            id=1,
            defaults={
                "name": "Arul Jothi",
                "tagline": "Genuine Parts. Every Ride.",
                "address": "124 Anna Salai, Chennai, Tamil Nadu 600002",
                "phone": "+919876543210",
                "whatsapp": "+919876543210",
                "email": "support@aruljothi.in",
                "gstin": "33AABCA8812R1Z5",
                "hours": "Mon - Sat: 9:00 AM - 8:30 PM",
                "delivery_fee": Decimal("49.00"),
                "free_delivery_above": Decimal("999.00"),
                "social_links": {
                    "instagram": "https://instagram.com",
                    "youtube": "https://youtube.com",
                    "facebook": "https://facebook.com",
                    "x": "https://x.com",
                    "linkedin": "https://linkedin.com",
                },
            },
        )

        # 6. Suppliers, Sample Orders, Reviews & Notifications
        Supplier.objects.get_or_create(
            name="Hero & Honda Genuine Hub",
            defaults={
                "contact_person": "Murugan S",
                "phone": "+919840123456",
                "gstin": "33AABCH1234K1Z2",
                "address": "GP Road Auto Market, Chennai",
            },
        )
        Supplier.objects.get_or_create(
            name="Chennai Two-Wheeler Distributors",
            defaults={
                "contact_person": "Velan K",
                "phone": "+919840654321",
                "gstin": "33AABCZ9876M1Z8",
                "address": "Pudupet Spares Lane, Chennai",
            },
        )

        Review.objects.get_or_create(
            part=parts_by_sku["AJ-OIL-001"],
            user=main_customer,
            defaults={"rating": 5, "comment": "100% genuine seal pack for my Splendor Plus. Fast delivery."},
        )

        if not Order.objects.exists():
            sample_part = parts_by_sku["AJ-OIL-001"]
            sample_part_2 = parts_by_sku["AJ-BRK-017"]
            taxable1, tax1, line1 = compute_item_gst(unit_price=sample_part.price, quantity=1, gst_rate=sample_part.gst_rate)
            taxable2, tax2, line2 = compute_item_gst(unit_price=sample_part_2.price, quantity=2, gst_rate=sample_part_2.gst_rate)
            total_tax = tax1 + tax2
            cgst, sgst, igst = split_gst_taxes(total_tax=total_tax, customer_state_code="33")
            order = Order.objects.create(
                order_number="AJ-ORD-2026-000101",
                source=OrderSource.APP,
                customer=main_customer,
                customer_name=main_customer.name,
                customer_phone=main_customer.phone,
                whatsapp_number=main_customer.whatsapp_number or main_customer.phone,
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
                address_snapshot={"label": "Home", "line1": "42 Mount Road", "city": "Chennai", "pincode": "600032"},
            )
            OrderItem.objects.create(
                order=order,
                part=sample_part,
                part_name_snapshot=sample_part.name,
                sku_snapshot=sample_part.sku,
                hsn_snapshot=sample_part.hsn_code,
                quantity=1,
                unit_price=sample_part.price,
                gst_rate=sample_part.gst_rate,
                tax_amount=tax1,
                line_total=line1,
            )
            OrderItem.objects.create(
                order=order,
                part=sample_part_2,
                part_name_snapshot=sample_part_2.name,
                sku_snapshot=sample_part_2.sku,
                hsn_snapshot=sample_part_2.hsn_code,
                quantity=2,
                unit_price=sample_part_2.price,
                gst_rate=sample_part_2.gst_rate,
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
                user=main_customer,
                title="Welcome to Arul Jothi",
                defaults={
                    "type": "system",
                    "body": "Genuine two-wheeler spares & accessories ready for your Hero Splendor Plus.",
                },
            )

        Cart.objects.get_or_create(user=main_customer)

        self.stdout.write(
            self.style.SUCCESS(
                f"Arul Jothi seed complete! Brands: {Brand.objects.count()}, "
                f"Models: {VehicleModel.objects.count()}, "
                f"Categories: {PartCategory.objects.count()}, "
                f"Parts: {Part.objects.count()}"
            )
        )
