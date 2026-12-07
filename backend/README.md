# MotoSpare 2026 Backend

Django 5 + DRF + SimpleJWT + Channels (ASGI / Daphne) + MySQL backend.

## Local Setup

```bash
cd backend
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
copy .env.example .env
python manage.py migrate
python manage.py create_shopkeeper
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
