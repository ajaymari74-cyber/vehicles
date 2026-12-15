# Arul Jothi v2 — Architecture & Design Decisions

1. **Product Scope & Image Provenance**
   - Brand: **Arul Jothi** (`"Genuine Parts. Every Ride."`), exclusively Indian two-wheelers (motorcycles, scooters, mopeds, electric 2Ws) — zero car data.
   - `catalog_seed.json` loads **23 brands, 223 bike models (with segment), 10 top categories, and 142 sub-categories**, plus starter demo spare parts/accessories flagged `is_demo=True` with sample prices (`"Sample price - verify before selling"`).
   - **Image pipeline (`apps/catalog/services/image_fetcher.py`):** Pulls open-license bike model photos, brand logos, category photos, and part images from **Wikimedia Commons / Wikipedia** (plus Pexels/Unsplash when `PEXELS_KEY` / `UNSPLASH_KEY` are configured), converts to multi-size **WebP** (`thumb` 200px, `card` 600px, `detail` 1200px) in `media/`, and records `image_credit` + `image_status` (`ok|fallback|pending`).
   - **Commercial Notice:** Internet-fetched images carry open-license attribution; for full commercial retail deployment, shop admins should gradually replace starter photos with original in-shop camera photos via the product upload tool or Admin **Image Issues** screen.

2. **Unified Auth & Role Matrix**
   - Single entry point: `Splash -> Onboarding (first launch) -> Login` (Phone + OTP for customers with new-user registration; subtle *"Shop login (Staff / Admin)"* toggle switching the exact same screen to Phone + Password).
   - `POST /api/v1/auth/login/` handles both Password and OTP logins and returns `role` (`customer`, `staff`, `admin`/`shopkeeper`).
   - Strict server-side serializer stripping:
     - **Customers/Anonymous** never receive `cost_price`, `purchase_price`, `shelf_no`, `rack_no`, `bin_no`, `warehouse_notes`, or exact integer `stock` (`stock_status` / `stock_label` returned instead).
     - **Staff** receive `shelf_no`, `rack_no`, `bin_no`, and exact `stock`, but never `cost_price` or business margin metrics.
     - **Admin** receives all Staff fields + `cost_price`, `margin_percent`, `supplier_name`, `last_purchased_at`, `last_sold_at`, `sold_30d`, `stock_value`, `is_dead_stock`, and `AuditLog`.
   - Default fallback if `showcaseview` / `speech_to_text` native plugins are absent offline: implemented custom lightweight coach-mark overlay & mic search prompt using Flutter built-ins so Web, Desktop, and Android builds compile reliably without Play-Services mic blockers.
