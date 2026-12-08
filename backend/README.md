# MotoSpare 2026 Backend

Django 5 + DRF + SimpleJWT + Channels (Daphne ASGI) + Local MySQL 8.

## Local Setup

1. Create the MySQL database in MySQL CLI (`mysql -u root -p`):
   ```sql
   CREATE DATABASE IF NOT EXISTS motospare CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   ```

2. Configure `.env` and run migrations + seed data:
   ```bash
   cd backend
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   copy .env.example .env
   python manage.py migrate
   python manage.py seed_demo_data
   daphne -b 0.0.0.0 -p 8000 config.asgi:application
   ```

- Swagger API Docs: `http://localhost:8000/api/docs/`
- Health Check: `http://localhost:8000/health/`
- WebSocket: `ws://localhost:8000/ws/updates/?token=<JWT>`

## Running Tests & Linting

```bash
pytest
ruff check .
```
