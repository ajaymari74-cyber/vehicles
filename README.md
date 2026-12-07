# MotoSpare 2026 — Multi-Vehicle Spare Parts Marketplace & Shop Management

Full-stack mobile marketplace and shop management system built with **Flutter (Material 3, Riverpod, go_router, Dio, Freezed, Drift)** and **Django 5 + DRF + Django Channels (Daphne ASGI) + MySQL**.

Supports **8 vehicle segments**: Bikes, Scooters, Cars, SUVs, Auto-Rickshaws, Trucks, Tractors, and Electric Vehicles (EVs).

---

## Architecture

```text
Flutter Mobile App (Android / iOS)
  ├── REST (Dio + JWT Auto-Refresh) ──▶ Django 5 + DRF + SimpleJWT
  ├── WebSocket (web_socket_channel) ─▶ Django Channels + Daphne (ASGI)
  ├── Offline Cache & POS Queue ──────▶ Drift (SQLite)
  └── Push Alerts ────────────────────▶ Firebase Cloud Messaging (FCM)
                                               │
                                    MySQL (utf8mb4) / TiDB Cloud
                                    Cloudinary (Images)
                                    Redis (Optional Channel Layer)
```

---

## Features Implemented

### Customer App
- **Splash & Onboarding:** Cold-start-friendly `"Waking up server..."` retry flow + 3-screen animated onboarding.
- **Auth:** JWT phone/email login, registration, automatic refresh, logout token blacklisting.
- **Home:** Primary vehicle selector chip, debounced search + barcode scanner, category chips, featured deals, compatible parts grid.
- **My Garage:** Add vehicles (`VehicleType -> Brand -> Model -> Variant/Year/Fuel`), set primary, filter parts to exact fit.
- **Catalog & Part Details:** Vehicle hierarchy drill-down, grid/list toggle, filter/sort bottom sheet, zoomable gallery, `"Fits your vehicle"` compatibility check, live stock badge, warranty/HSN/GST info.
- **Cart & Checkout:** Stepper, saved addresses, Delivery / Store Pickup, Dummy payment provider (Razorpay-ready interface), order confirmation.
- **Orders & Tracking:** Live order timeline, cancel order (restores stock atomically), GST Tax Invoice PDF download/share.
- **Wishlist, Notifications & Profile:** Saved parts, notifications center, dark/light theme switcher.

### Shopkeeper & Staff App
- **Bento Dashboard:** Animated KPI counters (Revenue, Orders, Pending, Low Stock), 14-day revenue bar chart (`fl_chart`), live low-stock banner, Quick-Bill FAB.
- **Inventory:** Search, low-stock filter, atomic stock adjustment, multi-image upload (Cloudinary-ready), stock movement ledger history.
- **POS Billing:** Fast search + barcode scan, customer lookup by phone, discount, Cash/UPI/Card, **offline POS queue with idempotency keys**, instant GST Invoice PDF print/share.
- **Orders, Customers, Suppliers & Reports:** Order status workflow, customer call/WhatsApp launch, supplier Purchase Orders + receive into stock, category pie chart, top-selling parts, CSV export.

---

## Quick Start (Local Development)

### 1. Backend
```bash
cd backend
python -m venv .venv
.venv\Scripts\activate      # Windows (or: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env      # Set DATABASE_URL for MySQL, or leave empty for SQLite dev
python manage.py migrate
python manage.py seed_demo_data
daphne -b 0.0.0.0 -p 8000 config.asgi:application
```
- Swagger API Docs: `http://localhost:8000/api/docs/`
- Health Check: `http://localhost:8000/health/`
- WebSocket: `ws://localhost:8000/ws/updates/?token=<JWT>`

### 2. Mobile (Flutter)
```bash
cd mobile
flutter pub get
dart run build_runner build --delete-conflicting-outputs
flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000/api --dart-define=WS_URL=ws://10.0.2.2:8000/ws/updates/
```
*(Use `10.0.2.2` for the Android Emulator, or your machine's LAN IP for a physical device.)*

---

## Demo Credentials (seeded by `seed_demo_data`)

| Role | Phone | Email | Password |
|---|---|---|---|
| **Shopkeeper (Admin)** | `+919876543210` | `admin@motospare.in` | `MotoSpare@2026` |
| **Staff (POS & Orders)** | `+919876543211` | `staff@motospare.in` | `Staff@2026` |
| **Customer** | `+919876543212` | `rider@motospare.in` | `Customer@2026` |

---

## Testing & Linting

```bash
# Backend
cd backend
pytest
ruff check .

# Mobile
cd mobile
flutter analyze
flutter test
```

---

## Release Build (Android APK / AAB)

1. Generate an upload keystore (`keytool -genkey -v -keystore upload-keystore.jks -keyalg RSA -keysize 2048 -validity 10000 -alias upload`) and keep it **outside Git**.
2. Build signed release with your deployed Render URL (`https://` + `wss://`):
```bash
cd mobile
flutter build appbundle --release \
  --obfuscate --split-debug-info=build/symbols \
  --dart-define=API_BASE_URL=https://<your-app>.onrender.com/api \
  --dart-define=WS_URL=wss://<your-app>.onrender.com/ws/updates/
```

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for click-by-click Render + TiDB Cloud + Cloudinary + FCM + UptimeRobot deployment steps, and [docs/DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md) for UI tokens.
