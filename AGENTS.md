# MotoSpare Project Rules

## Stack
- Backend: Python 3.12+, Django 5, DRF, SimpleJWT, Channels (ASGI/Daphne), MySQL (via DATABASE_URL).
- Mobile: Flutter (latest stable), Dart 3, Material 3, Riverpod, go_router, Dio, freezed.

## Code quality
- Clean architecture. Backend: apps split by domain, thin views, business logic in services.py.
- Flutter: feature-first folders (data / domain / presentation). No business logic in widgets.
- Null-safe, strongly typed, no dynamic where avoidable. Run `flutter analyze` and `ruff` clean.
- Never hardcode secrets, URLs or keys. Use environment variables / .env (git-ignored).
- All money uses DecimalField (backend) and integer paise or Decimal-safe handling (mobile).
- Every endpoint: authentication, permission check, validation, pagination, proper HTTP codes.
- Stock changes ALWAYS inside transaction.atomic() with select_for_update().
- Write tests for services and critical endpoints.

## Workflow
- Plan first, list files to be changed, then implement.
- After each phase: run the app/tests, fix errors, give a short summary and run instructions.
- Commit-ready code with clear commit messages.
- Do not remove existing features unless asked.

## UI rules
- Follow the design system in docs/DESIGN_SYSTEM.md. Never use default unstyled widgets.
- Every screen needs: loading (shimmer), empty, error (with retry), and offline states.
- Support light and dark mode, text scaling, and 48dp minimum touch targets.
