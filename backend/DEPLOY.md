# Arul Jothi Backend & Mobile Deployment Guide

## 1. Environment Variables (`backend/.env`)

```ini
SECRET_KEY=<generate-random-secret>
DEBUG=False
ALLOWED_HOSTS=localhost,127.0.0.1,.catalystappsail.in,.catalystappsail.com
DATABASE_URL=mysql://<user>:<password>@<host>:3306/<database>
SHOP_NAME=Arul Jothi
SHOP_TAGLINE=Genuine Parts. Every Ride.
SHOP_GSTIN=33AABCA8812R1Z5
SHOP_STATE_CODE=33
SHOP_ADDRESS=124 Anna Salai, Chennai, Tamil Nadu 600002
SHOP_PHONE=+919876543210
DEV_OTP=123456
ALLOW_DEV_OTP=True
WHATSAPP_TOKEN=<whatsapp-cloud-api-token>
WHATSAPP_PHONE_ID=<whatsapp-business-phone-id>
RAZORPAY_KEY_ID=<razorpay-key-id>
RAZORPAY_KEY_SECRET=<razorpay-key-secret>
RAZORPAY_WEBHOOK_SECRET=<razorpay-webhook-secret>
```

## 2. Database Setup & Seeding

```powershell
Set-Location backend
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py seed_demo
.\.venv\Scripts\python.exe manage.py collectstatic --noinput
```

### Demo Accounts (OTP `123456` in dev)
- **Admin (Owner):** `+919999999991` / `ArulJothi@2026`
- **Staff (Shopkeeper):** `+919999999992` / `Staff@2026`
- **Customer:** `+919999999993` / `Customer@2026`

## 3. Deploying Backend to Zoho Catalyst AppSail

```powershell
catalyst deploy --only appsail:AppSail -ni
```

Live AppSail URL: `https://appsail-50048725514.development.catalystappsail.in`

## 4. Building Flutter Release APK & Web

```powershell
Set-Location mobile
flutter build apk --release --dart-define-from-file=.env.local.json
flutter build web --release --dart-define-from-file=.env.local.json
```
