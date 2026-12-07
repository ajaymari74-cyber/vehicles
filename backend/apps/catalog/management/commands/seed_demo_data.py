"""Seed realistic multi-vehicle spare parts demo data (50+ parts)."""
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.accounts.models import Address, CustomerProfile, User, UserRole
from apps.catalog.models import (
    Brand,
    FuelType,
    Part,
    PartCategory,
    PartCompatibility,
    PartImage,
    VehicleModel,
    VehicleType,
    VehicleVariant,
)
from apps.inventory.models import StockMovement, StockMovementReason, Supplier


class Command(BaseCommand):
    help = "Seed realistic demo data across bikes, scooters, cars, SUVs, autos, trucks, tractors, and EVs."

    @transaction.atomic
    def handle(self, *args, **options) -> None:
        self.stdout.write("Seeding MotoSpare demo data...")

        # 1. Demo users
        shopkeeper, _ = User.objects.get_or_create(
            phone="+919876543210",
            defaults={
                "email": "admin@motospare.in",
                "name": "Rajesh (Owner)",
                "role": UserRole.SHOPKEEPER,
                "is_staff": True,
                "is_superuser": True,
            },
        )
        shopkeeper.set_password("MotoSpare@2026")
        shopkeeper.save()

        staff, _ = User.objects.get_or_create(
            phone="+919876543211",
            defaults={
                "email": "staff@motospare.in",
                "name": "Karthik (Billing Staff)",
                "role": UserRole.STAFF,
            },
        )
        staff.set_password("Staff@2026")
        staff.save()

        customer, _ = User.objects.get_or_create(
            phone="+919876543212",
            defaults={
                "email": "rider@motospare.in",
                "name": "Arun Sharma",
                "role": UserRole.CUSTOMER,
            },
        )
        customer.set_password("Customer@2026")
        customer.save()
        CustomerProfile.objects.get_or_create(user=customer)
        Address.objects.get_or_create(
            user=customer,
            label="Home",
            defaults={
                "recipient_name": "Arun Sharma",
                "phone": "+919876543212",
                "line1": "42 Mount Road",
                "line2": "Guindy",
                "city": "Chennai",
                "state": "Tamil Nadu",
                "pincode": "600032",
                "is_default": True,
            },
        )

        # 2. Suppliers
        suppliers_data = [
            ("Bosch Mobility India", "Suresh Menon", "+919840011111", "orders@boschparts.example", "33AABCB1234F1Z5"),
            ("Minda & Uno Parts Hub", "Pradeep Jain", "+919840022222", "supply@unominda.example", "07AAACU5522K1Z1"),
            ("TVS & Bajaj OEM Distributors", "Vikram Rao", "+919840033333", "sales@tvsbajaj.example", "33AAACT7788P1Z9"),
        ]
        for name, contact, phone, email, gstin in suppliers_data:
            Supplier.objects.get_or_create(
                name=name,
                defaults={
                    "contact_person": contact,
                    "phone": phone,
                    "email": email,
                    "gstin": gstin,
                    "address": "Industrial Estate, Chennai",
                },
            )

        # 3. Vehicle Types -> Brands -> Models -> Variants
        vehicle_specs = [
            ("Bike", "two_wheeler", [
                ("Royal Enfield", [("Classic 350", [("Signals / Reborn", 2021, 2026, FuelType.PETROL, "349cc")])]),
                ("Bajaj", [("Pulsar 150", [("Twin Disc BS6", 2020, 2026, FuelType.PETROL, "149cc")])]),
                ("Yamaha", [("R15 V4", [("ABS Racing", 2021, 2026, FuelType.PETROL, "155cc")])]),
            ]),
            ("Scooter", "electric_moped", [
                ("Honda", [("Activa 6G", [("Standard / DLX", 2020, 2026, FuelType.PETROL, "109cc")])]),
                ("TVS", [("Jupiter 125", [("Disc SmartXonnect", 2021, 2026, FuelType.PETROL, "124cc")])]),
            ]),
            ("Car", "directions_car", [
                ("Maruti Suzuki", [
                    ("Swift", [("VXi / ZXi Petrol", 2018, 2025, FuelType.PETROL, "1197cc")]),
                    ("Baleno", [("Alpha 1.2L", 2019, 2026, FuelType.PETROL, "1197cc")]),
                ]),
                ("Hyundai", [("i20", [("Sportz 1.2 / 1.5 CRDi", 2020, 2026, FuelType.DIESEL, "1493cc")])]),
            ]),
            ("SUV", "airport_shuttle", [
                ("Mahindra", [("Scorpio-N", [("Z8L Diesel 4WD", 2022, 2026, FuelType.DIESEL, "2184cc")])]),
                ("Tata", [("Harrier", [("XZ+ Kryotec", 2020, 2026, FuelType.DIESEL, "1956cc")])]),
            ]),
            ("Auto-Rickshaw", "electric_rickshaw", [
                ("Bajaj Auto", [("RE Compact", [("CNG / LPG 4S", 2018, 2026, FuelType.CNG, "236cc")])]),
                ("Piaggio", [("Ape Xtra", [("LDX Diesel", 2019, 2026, FuelType.DIESEL, "599cc")])]),
            ]),
            ("Truck", "local_shipping", [
                ("Tata Motors", [("Prima 5530.S", [("BS6 Heavy Haul", 2020, 2026, FuelType.DIESEL, "6700cc")])]),
                ("Ashok Leyland", [("Dost+", [("LSBS6 Pickup", 2020, 2026, FuelType.DIESEL, "1478cc")])]),
            ]),
            ("Tractor", "agriculture", [
                ("Mahindra Tractors", [("Arjun Novo 605", [("DI-i 4WD", 2019, 2026, FuelType.DIESEL, "3531cc")])]),
                ("John Deere", [("5310", [("GearPro Trem IV", 2021, 2026, FuelType.DIESEL, "2900cc")])]),
            ]),
            ("EV", "electric_car", [
                ("Ather", [("450X", [("Gen 3 3.7kWh", 2022, 2026, FuelType.EV, "6.4kW PMSM")])]),
                ("Ola Electric", [("S1 Pro", [("Gen 2 4kWh", 2023, 2026, FuelType.EV, "11kW")])]),
                ("Tata EV", [("Nexon.ev", [("LR Empowered+", 2023, 2026, FuelType.EV, "40.5kWh")])]),
            ]),
        ]

        variants_by_type: dict[str, list[VehicleVariant]] = {}
        for idx, (vtype_name, icon, brands_list) in enumerate(vehicle_specs):
            vtype, _ = VehicleType.objects.get_or_create(
                name=vtype_name,
                defaults={"icon": icon, "sort_order": idx},
            )
            variants_by_type[vtype_name] = []
            for b_name, models_list in brands_list:
                brand, _ = Brand.objects.get_or_create(
                    vehicle_type=vtype,
                    name=b_name,
                    defaults={"logo_url": ""},
                )
                for m_name, variants_list in models_list:
                    vmodel, _ = VehicleModel.objects.get_or_create(brand=brand, name=m_name)
                    for var_name, y_from, y_to, fuel, cc in variants_list:
                        variant, _ = VehicleVariant.objects.get_or_create(
                            model=vmodel,
                            name=var_name,
                            defaults={
                                "year_from": y_from,
                                "year_to": y_to,
                                "fuel_type": fuel,
                                "engine_cc": cc,
                            },
                        )
                        variants_by_type[vtype_name].append(variant)

        # 4. Categories
        categories_spec = [
            ("Engine & Filters", "engineering"),
            ("Brakes & Pads", "disc_full"),
            ("Electrical & Ignition", "bolt"),
            ("Suspension & Steering", "settings_input_component"),
            ("Clutch & Transmission", "settings"),
            ("Body & Lighting", "lightbulb"),
            ("Oils & Lubricants", "oil_barrel"),
            ("EV Power & Thermal", "battery_charging_full"),
        ]
        cats: dict[str, PartCategory] = {}
        for idx, (cname, icon) in enumerate(categories_spec):
            cat, _ = PartCategory.objects.get_or_create(
                name=cname,
                defaults={"icon": icon, "sort_order": idx},
            )
            cats[cname] = cat

        # 5. 52 Realistic Spare Parts across all 8 vehicle types
        parts_seed = [
            # Bike (8)
            ("Engine & Filters", "Royal Enfield", "RE Classic 350 Oil Filter Kit", "MS-BK-001", "RE-575139", "890100000001", "220.00", "260.00", "140.00", "18.00", "8421", 28, 6, 6, True, ["Bike"]),
            ("Brakes & Pads", "Brembo", "Front Sintered Disc Brake Pad Set", "MS-BK-002", "RE-888412", "890100000002", "680.00", "820.00", "450.00", "28.00", "8714", 16, 5, 12, True, ["Bike"]),
            ("Clutch & Transmission", "Rolon", "Brass O-Ring Chain & Sprocket Kit 428H", "MS-BK-003", "ROL-428-132", "890100000003", "1850.00", "2190.00", "1300.00", "28.00", "8714", 11, 4, 12, True, ["Bike"]),
            ("Electrical & Ignition", "NGK", "Iridium IX Spark Plug CR8EIX", "MS-BK-004", "NGK-4218", "890100000004", "540.00", "650.00", "370.00", "28.00", "8511", 40, 10, 6, False, ["Bike", "Scooter"]),
            ("Suspension & Steering", "Gabriel", "Front Fork Oil Seal & Dust Boot Pair", "MS-BK-005", "GAB-FS-37", "890100000005", "320.00", "390.00", "190.00", "18.00", "4016", 24, 6, 6, False, ["Bike"]),
            ("Body & Lighting", "Minda", "LED Projector Headlight Assembly 7-Inch", "MS-BK-006", "MIN-HL-700", "890100000006", "2450.00", "2999.00", "1750.00", "18.00", "8512", 4, 5, 12, True, ["Bike"]),
            ("Oils & Lubricants", "Motul", "7100 4T 10W-50 Full Synthetic Oil 1.5L", "MS-BK-007", "MOT-7100-15", "890100000007", "1180.00", "1350.00", "890.00", "18.00", "2710", 35, 8, 0, True, ["Bike"]),
            ("Clutch & Transmission", "FCC", "6-Plate Heavy Duty Clutch Plate Set", "MS-BK-008", "FCC-CP-350", "890100000008", "1120.00", "1390.00", "760.00", "28.00", "8714", 9, 4, 6, False, ["Bike"]),

            # Scooter (6)
            ("Clutch & Transmission", "Bando", "Activa 6G / Jupiter Kevlar CVT Drive Belt", "MS-SC-001", "BAN-23100-K0L", "890100000009", "620.00", "760.00", "410.00", "28.00", "4010", 22, 6, 12, True, ["Scooter"]),
            ("Clutch & Transmission", "Honda Genuine", "Variator Roller Weight Set (6 Pcs)", "MS-SC-002", "HON-22123-K0L", "890100000010", "290.00", "350.00", "180.00", "28.00", "8714", 30, 8, 6, False, ["Scooter"]),
            ("Brakes & Pads", "ASK", "Rear Drum Brake Shoe Kit with Springs", "MS-SC-003", "ASK-BS-110", "890100000011", "260.00", "320.00", "160.00", "28.00", "8714", 3, 5, 6, False, ["Scooter"]),
            ("Engine & Filters", "Honda Genuine", "Viscous Air Filter Element Activa 6G", "MS-SC-004", "HON-17210-K0L", "890100000012", "240.00", "285.00", "150.00", "18.00", "8421", 42, 10, 6, False, ["Scooter"]),
            ("Electrical & Ignition", "Exide", "Xplore 12V 4Ah VRLA Maintenance-Free Battery", "MS-SC-005", "EXD-XLTZ4", "890100000013", "1150.00", "1380.00", "850.00", "28.00", "8507", 14, 4, 24, True, ["Scooter", "Bike"]),
            ("Suspension & Steering", "Endurance", "Rear Hydraulic Shock Absorber", "MS-SC-006", "END-SA-125", "890100000014", "1050.00", "1260.00", "740.00", "28.00", "8714", 8, 3, 12, False, ["Scooter"]),

            # Car (10)
            ("Engine & Filters", "Mahle", "Swift / Baleno K12M Engine Oil Filter", "MS-CR-001", "MAR-16510M68K00", "890100000015", "185.00", "230.00", "110.00", "18.00", "8421", 55, 12, 6, True, ["Car"]),
            ("Engine & Filters", "Purolator", "Activated Carbon Cabin AC Air Filter", "MS-CR-002", "PUR-CF-902", "890100000016", "420.00", "540.00", "260.00", "18.00", "8421", 26, 6, 6, False, ["Car"]),
            ("Brakes & Pads", "Bosch", "Front Ceramic Brake Pad Set (4 Pcs)", "MS-CR-003", "BSH-0986AB42", "890100000017", "1690.00", "2050.00", "1180.00", "28.00", "8708", 18, 5, 12, True, ["Car"]),
            ("Brakes & Pads", "TRW", "Ventilated Front Brake Rotor Disc (Pair)", "MS-CR-004", "TRW-DF6140", "890100000018", "3250.00", "3890.00", "2400.00", "28.00", "8708", 6, 3, 12, False, ["Car"]),
            ("Clutch & Transmission", "Valeo", "3-Piece Clutch Kit (Plate + Cover + Bearing)", "MS-CR-005", "VAL-826812", "890100000019", "4450.00", "5200.00", "3350.00", "28.00", "8708", 5, 3, 12, True, ["Car"]),
            ("Suspension & Steering", "Monroe", "Front MacPherson Strut Shock Absorber", "MS-CR-006", "MON-G7211", "890100000020", "2180.00", "2650.00", "1580.00", "28.00", "8708", 10, 4, 12, False, ["Car"]),
            ("Suspension & Steering", "Rane", "Lower Control Arm & Ball Joint Assembly", "MS-CR-007", "RAN-LCA-402", "890100000021", "1580.00", "1890.00", "1120.00", "28.00", "8708", 12, 4, 12, False, ["Car"]),
            ("Body & Lighting", "Bosch", "Aerotwin Frameless Wiper Blade Pair 22/16", "MS-CR-008", "BSH-3397014", "890100000022", "790.00", "980.00", "520.00", "18.00", "8512", 29, 6, 6, True, ["Car", "SUV"]),
            ("Electrical & Ignition", "Denso", "Alternator Assembly 90A 12V", "MS-CR-009", "DEN-104210", "890100000023", "7850.00", "9200.00", "6100.00", "28.00", "8511", 2, 3, 12, False, ["Car"]),
            ("Oils & Lubricants", "Castrol", "EDGE 5W-30 Full Synthetic Engine Oil 3.5L", "MS-CR-010", "CAS-5W30-35", "890100000024", "2290.00", "2650.00", "1780.00", "18.00", "2710", 21, 6, 0, True, ["Car"]),

            # SUV (6)
            ("Engine & Filters", "Mahindra Genuine", "mHawk / Kryotec Spin-On Diesel Fuel Filter", "MS-SV-001", "MAH-1001G12", "890100000025", "1150.00", "1390.00", "820.00", "18.00", "8421", 19, 5, 6, False, ["SUV"]),
            ("Brakes & Pads", "Brembo", "Heavy-SUV Rear Disc Brake Pad Set", "MS-SV-002", "BRE-P49045", "890100000026", "2490.00", "2950.00", "1790.00", "28.00", "8708", 11, 4, 12, True, ["SUV"]),
            ("Suspension & Steering", "Gabriel", "Heavy Duty Gas-Charged SUV Rear Damper", "MS-SV-003", "GAB-G55901", "890100000027", "2890.00", "3450.00", "2100.00", "28.00", "8708", 7, 3, 12, False, ["SUV"]),
            ("Clutch & Transmission", "LuK", "Dual Mass Flywheel & Concentric Slave Cylinder", "MS-SV-004", "LUK-624350", "890100000028", "14500.00", "17200.00", "11400.00", "28.00", "8708", 3, 2, 12, False, ["SUV"]),
            ("Body & Lighting", "Lumax", "Bi-LED Fog Lamp Projector Kit", "MS-SV-005", "LUM-FL-900", "890100000029", "3150.00", "3800.00", "2280.00", "18.00", "8512", 9, 3, 12, True, ["SUV"]),
            ("Oils & Lubricants", "Shell", "Helix Ultra 5W-40 Diesel/Petrol 5L", "MS-SV-006", "SHL-HU-540", "890100000030", "3650.00", "4200.00", "2850.00", "18.00", "2710", 14, 4, 0, False, ["SUV"]),

            # Auto-Rickshaw (5)
            ("Engine & Filters", "Bajaj Genuine", "RE Compact CNG/LPG Piston Ring & Gasket Kit", "MS-AU-001", "BAJ-AA10190", "890100000031", "980.00", "1190.00", "690.00", "28.00", "8409", 17, 5, 6, False, ["Auto-Rickshaw"]),
            ("Clutch & Transmission", "Bajaj Genuine", "3-Wheeler Differential Axle Shaft & Boot", "MS-AU-002", "BAJ-241711", "890100000032", "1340.00", "1620.00", "940.00", "28.00", "8708", 12, 4, 6, False, ["Auto-Rickshaw"]),
            ("Brakes & Pads", "TVS Girling", "Auto Wheel Cylinder & Brake Shoe Assembly", "MS-AU-003", "TVS-WC-301", "890100000033", "590.00", "720.00", "390.00", "28.00", "8708", 24, 6, 6, False, ["Auto-Rickshaw"]),
            ("Electrical & Ignition", "Varroc", "3-Wheeler Magneto Stator Coil Plate", "MS-AU-004", "VAR-ST-236", "890100000034", "1490.00", "1780.00", "1050.00", "28.00", "8511", 4, 5, 6, False, ["Auto-Rickshaw"]),
            ("Suspension & Steering", "Gabriel", "Front Fork Helical Spring & Damper Set", "MS-AU-005", "GAB-AU-11", "890100000035", "820.00", "990.00", "560.00", "28.00", "8708", 15, 4, 6, False, ["Auto-Rickshaw"]),

            # Truck (6)
            ("Engine & Filters", "Fleetguard", "BS6 Heavy-Duty Primary Air Filter & Safety Element", "MS-TR-001", "FLG-AF2650", "890100000036", "2850.00", "3400.00", "2100.00", "18.00", "8421", 13, 4, 6, True, ["Truck"]),
            ("Engine & Filters", "Bosch", "Common Rail Diesel Injector Nozzle BS6", "MS-TR-002", "BSH-0445120", "890100000037", "11800.00", "13900.00", "9200.00", "28.00", "8409", 4, 2, 12, False, ["Truck"]),
            ("Brakes & Pads", "WABCO", "Air Brake Chamber Type 24/24 Spring", "MS-TR-003", "WAB-925432", "890100000038", "3950.00", "4600.00", "2950.00", "28.00", "8708", 8, 3, 12, False, ["Truck"]),
            ("Clutch & Transmission", "Eaton", "395mm Heavy Commercial Clutch Pressure Plate", "MS-TR-004", "EAT-128990", "890100000039", "9600.00", "11400.00", "7400.00", "28.00", "8708", 5, 2, 12, False, ["Truck"]),
            ("Suspension & Steering", "Jamna Auto", "Parabolic Multi-Leaf Spring Shackle Pin Kit", "MS-TR-005", "JAM-LS-5530", "890100000040", "1850.00", "2200.00", "1320.00", "28.00", "7320", 16, 4, 6, False, ["Truck"]),
            ("Oils & Lubricants", "Gulf", "Superfleet Supreme 15W-40 CI-4+ Diesel 15L", "MS-TR-006", "GLF-15W40-15", "890100000041", "4850.00", "5600.00", "3800.00", "18.00", "2710", 10, 3, 0, True, ["Truck", "Tractor"]),

            # Tractor (5)
            ("Engine & Filters", "Donaldson", "Tractor Dual-Stage Cyclonic Air Cleaner Filter", "MS-TC-001", "DON-P781039", "890100000042", "1390.00", "1680.00", "980.00", "18.00", "8421", 15, 4, 6, False, ["Tractor"]),
            ("Clutch & Transmission", "Valeo", "Dual-Clutch PTO & Main Assembly 12-Inch", "MS-TC-002", "VAL-TR-120", "890100000043", "8900.00", "10500.00", "6800.00", "18.00", "8708", 4, 2, 12, False, ["Tractor"]),
            ("Suspension & Steering", "Danfoss", "Hydrostatic Power Steering Orbitrol Valve", "MS-TC-003", "DAN-OSPC-100", "890100000044", "7400.00", "8800.00", "5600.00", "18.00", "8481", 3, 2, 12, False, ["Tractor"]),
            ("Brakes & Pads", "Oil-Immersed", "Sintered Wet Disc Brake Plate Set (4 Pcs)", "MS-TC-004", "OIB-TR-605", "890100000045", "2250.00", "2680.00", "1620.00", "18.00", "8708", 12, 4, 12, False, ["Tractor"]),
            ("Body & Lighting", "Hella", "Heavy-Duty LED Field Work Floodlight 48W", "MS-TC-005", "HEL-FL-48W", "890100000046", "1290.00", "1550.00", "880.00", "18.00", "8512", 20, 5, 12, True, ["Tractor", "Truck"]),

            # EV (6)
            ("EV Power & Thermal", "Gates", "Ather 450X Carbon Gates GT Belt Drive", "MS-EV-001", "GAT-GT3-450X", "890100000047", "2390.00", "2850.00", "1720.00", "18.00", "4010", 11, 4, 12, True, ["EV"]),
            ("EV Power & Thermal", "Ather Genuine", "750W Portable Smart EV Charger Adapter", "MS-EV-002", "ATH-CHG-750", "890100000048", "6950.00", "7990.00", "5300.00", "18.00", "8504", 5, 2, 12, True, ["EV"]),
            ("EV Power & Thermal", "Mahle Behr", "Nexon.ev Battery Chiller Thermal Expansion Valve", "MS-EV-003", "MAH-TXV-EV40", "890100000049", "4200.00", "4950.00", "3100.00", "18.00", "8481", 4, 2, 12, False, ["EV"]),
            ("EV Power & Thermal", "Bosch EV", "Regenerative Brake Vacuum & Wheel Speed Sensor", "MS-EV-004", "BSH-WSS-EV2", "890100000050", "1450.00", "1750.00", "990.00", "18.00", "9032", 14, 4, 12, False, ["EV"]),
            ("Brakes & Pads", "ByBre", "EV Low-Drag Ceramic Front & Rear Pad Kit", "MS-EV-005", "BYB-EV-LD01", "890100000051", "890.00", "1080.00", "590.00", "28.00", "8714", 21, 5, 12, True, ["EV"]),
            ("EV Power & Thermal", "Delta", "Type-2 CCS2 DC Fast Charge Port Cap & Harness", "MS-EV-006", "DLT-CCS2-09", "890100000052", "3450.00", "4100.00", "2550.00", "18.00", "8536", 2, 3, 12, False, ["EV"]),
        ]

        created_count = 0
        for (
            cat_name,
            brand_name,
            name,
            sku,
            oem,
            barcode,
            price,
            mrp,
            cost,
            gst,
            hsn,
            stock,
            low_thresh,
            warranty,
            featured,
            vtype_names,
        ) in parts_seed:
            part, created = Part.objects.get_or_create(
                sku=sku,
                defaults={
                    "category": cats[cat_name],
                    "brand_name": brand_name,
                    "name": name,
                    "oem_number": oem,
                    "barcode": barcode,
                    "description": (
                        f"Genuine {brand_name} {name} (OEM: {oem}). "
                        f"Precision-engineered spare part with {warranty}-month replacement warranty."
                    ),
                    "price": Decimal(price),
                    "mrp": Decimal(mrp),
                    "cost_price": Decimal(cost),
                    "gst_rate": Decimal(gst),
                    "hsn_code": hsn,
                    "stock": stock,
                    "low_stock_threshold": low_thresh,
                    "warranty_months": warranty,
                    "is_featured": featured,
                    "is_active": True,
                },
            )
            if created:
                created_count += 1
                StockMovement.objects.create(
                    part=part,
                    qty_change=stock,
                    stock_before=0,
                    stock_after=stock,
                    reason=StockMovementReason.ADJUSTMENT,
                    reference_id="SEED-2026",
                    note="Initial demo inventory seed",
                    actor=shopkeeper,
                )
                # Deterministic automotive placeholder image URL
                PartImage.objects.create(
                    part=part,
                    image_url=f"https://placehold.co/800x600/181B20/FF6B1A.png?text={sku}",
                    is_primary=True,
                    sort_order=0,
                )

            for vt in vtype_names:
                for variant in variants_by_type.get(vt, []):
                    PartCompatibility.objects.get_or_create(part=part, variant=variant)

        self.stdout.write(
            self.style.SUCCESS(
                f"Seed complete! Total parts in DB: {Part.objects.count()} (newly created: {created_count})."
            )
        )
