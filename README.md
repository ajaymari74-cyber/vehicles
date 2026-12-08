# MotoSpare 2026 — Multi-Vehicle Spare Parts Marketplace & Shop Management

Full-stack mobile marketplace and shop management system built with **Flutter (Material 3, Riverpod, `go_router`, Dio, Freezed, Drift)**, **Django 5 + DRF + Django Channels (Daphne ASGI)**, and **MySQL 8**.

Supports **8 vehicle segments**: Bikes, Scooters, Cars, SUVs, Auto-Rickshaws, Trucks, Tractors, and Electric Vehicles (EVs).

---

## Architecture

```text
Flutter Mobile App (Android)
  ├── REST (Dio + JWT Auto-Refresh) ──▶ Django 5 + DRF + SimpleJWT
  ├── WebSocket (web_socket_channel) ─▶ Django Channels + Daphne (ASGI)
  └── Offline Cache & POS Queue ──────▶ Drift (SQLite)
                                               │
                                    MySQL 8 (utf8mb4)
                                    Local Media (/media/)
```

---

## Quick Start (Flutter + Django + MySQL CLI)

### 1. Create MySQL Database (MySQL CLI)
```sql
CREATE DATABASE IF NOT EXISTS motospare CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

### 2. Start the Django Backend
```powershell
cd backend
.\.venv\Scripts\activate
python manage.py migrate
python manage.py seed_demo_data
daphne -b 0.0.0.0 -p 8000 config.asgi:application
```
- Swagger API Docs: `http://localhost:8000/api/docs/`
- Health Check: `http://localhost:8000/health/`
- WebSocket: `ws://localhost:8000/ws/updates/?token=<JWT>`

### 3. Run or Build the Flutter Mobile App
```powershell
cd mobile
flutter pub get
flutter run --dart-define-from-file=.env.local.json
```
Or run everything with one script from the project root:
```powershell
.\run_local.ps1          # Starts Daphne + runs Flutter
.\run_local.ps1 -BuildApk  # Rebuilds release APK with mobile\.env.local.json
```

---

## Demo Credentials (seeded by `seed_demo_data`)

| Role | Phone | Email | Password |
|---|---|---|---|
| **Shopkeeper (Admin)** | `+919876543210` | `admin@motospare.in` | `MotoSpare@2026` |
| **Staff (POS & Orders)** | `+919876543211` | `staff@motospare.in` | `Staff@2026` |
| **Customer** | `+919876543212` | `rider@motospare.in` | `Customer@2026` |

---

## Testing & Linting

```powershell
# Backend
cd backend
.\.venv\Scripts\pytest.exe
.\.venv\Scripts\ruff.exe check .

# Mobile
cd mobile
flutter analyze
flutter test
```

See [docs/DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md) for UI tokens and screen state standards.
