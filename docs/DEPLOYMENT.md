# MotoSpare 2026 Free Deployment Guide

Recommended stack: **Render (Django + Daphne ASGI/WebSocket)** + **TiDB Cloud Serverless / Aiven (MySQL)** + **Cloudinary (Images)** + **Firebase Cloud Messaging (Push)** + **UptimeRobot (Keep-Alive)**.

## 1. Database — TiDB Cloud Serverless (or Aiven MySQL)
1. Create a free account on **TiDB Cloud** -> **Create Cluster** -> **Serverless** (free tier).
2. Create a database named `motospare`.
3. Copy your host, port (`4000`), username, and password, and download the CA root certificate (`isrgrootx1.pem`).
4. Build `DATABASE_URL`:
   `mysql://<USER>:<PASSWORD>@<HOST>:4000/motospare`
5. Set `DB_SSL_CA` to the CA path (on Render, `/etc/ssl/certs/ca-certificates.crt` works for TiDB Cloud).

## 2. Images — Cloudinary
1. Sign up for a free Cloudinary account.
2. From the Dashboard, copy `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, and `CLOUDINARY_API_SECRET`.
3. Never store uploads on Render's ephemeral disk.

## 3. Backend — Render Web Service
1. Push this monorepo to GitHub.
2. On Render: **New** -> **Web Service** -> connect repository -> set **Root Directory** to `backend`.
3. **Build Command:** `./build.sh` (ensure `chmod +x backend/build.sh` or run `bash build.sh`).
4. **Start Command:** `daphne -b 0.0.0.0 -p $PORT config.asgi:application`
   *(Do not use gunicorn alone — Daphne is required for WebSocket `/ws/updates/`.)*
5. **Health Check Path:** `/health/`
6. Add environment variables:
   - `DJANGO_SETTINGS_MODULE=config.settings.production`
   - `SECRET_KEY=<long-random-string>`
   - `DEBUG=False`
   - `ALLOWED_HOSTS=<your-app>.onrender.com`
   - `DATABASE_URL=mysql://...`
   - `DB_SSL_CA=/etc/ssl/certs/ca-certificates.crt`
   - `CLOUDINARY_CLOUD_NAME=...`, `CLOUDINARY_API_KEY=...`, `CLOUDINARY_API_SECRET=...`
   - `CORS_ALLOW_ALL_ORIGINS=True` (or restrict to your web/admin domains)
   - `REDIS_URL=<upstash-rediss-url>` *(optional; defaults to `InMemoryChannelLayer` on single instance)*
   - `FIREBASE_CREDENTIALS_JSON=<single-line-service-account-json>` *(optional)*
7. Verify deployment at `https://<your-app>.onrender.com/api/docs/` and `https://<your-app>.onrender.com/health/`.

## 4. Keep Render Awake (Optional)
1. Create a free **UptimeRobot** HTTP(s) monitor.
2. URL: `https://<your-app>.onrender.com/health/` every **5 minutes**.

## 5. Flutter Production Build
Pass the deployed HTTPS + WSS URLs via `--dart-define`:
```bash
cd mobile
flutter build apk --release \
  --dart-define=API_BASE_URL=https://<your-app>.onrender.com/api \
  --dart-define=WS_URL=wss://<your-app>.onrender.com/ws/updates/
```
Note: Always use `wss://` (not `ws://`) in production. MotoSpare's splash screen automatically displays a friendly `"Waking up server..."` retry state for Render cold starts (~30–60s).
