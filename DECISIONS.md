# Arul Jothi — Architecture & Design Decisions

1. **Product Identity & Scope**
   - Brand name: **Arul Jothi** (`Arul Jothi Bike Spares & Accessories`), Tagline: **"Genuine Parts. Every Ride."**
   - Scope: Exclusively two-wheelers (commuter, sports, cruiser, adventure, scooters, mopeds, electric two-wheelers) — zero cars, trucks, or tractors.

2. **Role Preservation & Mapping**
   - Existing backend roles (`customer`, `staff`, `shopkeeper`) are preserved so all existing JWT tokens, Catalyst AppSail endpoints, and RBAC guards remain backwards-compatible:
     - `customer`: Customer app (guest-capable browse; login at Cart/Wishlist/Checkout/Orders)
     - `staff`: Shopkeeper / Counter Staff app (part finder with Shelf/Rack/Bin badge, stock adjust, counter walk-in billing)
     - `shopkeeper`: Admin / Owner app (full control center; `admin` accepted as an input alias in APIs and routed identically)

3. **OTP Auth + Password Login Compatibility**
   - Added `/api/auth/send-otp/`, `/api/auth/verify-otp/`, `/api/auth/register/` (phone + name + WhatsApp number + optional email + optional bike model), and `DELETE /api/auth/me/`.
   - Kept `/api/auth/login/` for email/password fallback and automated smoke tests.
   - Development OTP defaults to `123456` (`DEV_OTP` env var when `DEBUG=True` or `ALLOW_DEV_OTP=True`); max 5 verification attempts and 5-minute expiry.

4. **Database & API Versioning**
   - API routes are mounted at both `/api/` (legacy compatibility) and `/api/v1/` (versioned API from spec).
   - Added catalog/commerce/admin schema extensions on MySQL 8:
     - `User.whatsapp_number`, `Address.lat/lng`, `PhoneOTP`
     - `Brand.sort_order/logo`, `PartCategory.image_url/is_active`
     - `Part`: `part_number`, `specs`, `availability` (`in_stock` | `out_of_stock` | `hidden`), `shelf_no`, `rack_no`, `bin_no`, `warehouse_notes` (omitted from customer responses!)
     - `PartVariant`, `UpcomingStock`, `NotifyMe`, `Review`, `Banner`, `Coupon`, `CMSPage`, `ShopSettings`
     - `Order`: `delivery_fee`, `coupon_code`, `whatsapp_number`; `Invoice`: WhatsApp delivery status tracking (`whatsapp_status`, `whatsapp_message_id`, `sent_at`, `retry_count`, `last_error`)

5. **Images Strategy (Fast, Reliable, One-Click Sync)**
   - `seed_demo` and `fetch_catalog_images` (plus Admin "Fetch / Refresh Images" single-click action) download real photography where reachable and generate crisp studio-grade PNG renders into `backend/media/` (for logos, bikes, categories, banners, and 65+ bike spares/accessories), storing relative/served URLs directly in MySQL so zero broken links occur in offline/mobile environments.

6. **Visual Design System**
   - Dark-first `#0A0F1C` canvas, `#1B2234` cards, `#262E44` elevated inputs/chips, `#5B5FEF` indigo primary, `#8F94FF` primaryLight, **Rubik** typography (`google_fonts`), rounded `16dp` cards, `28dp` bottom sheets, and system-default theme with Light/Dark/System switch in Profile.
