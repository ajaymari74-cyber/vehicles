# MotoSpare 2026 Design System

## 1. Visual Direction
- **Aesthetic:** Precision automotive engineering — dark-first graphite surfaces paired with electric amber/orange performance accents and crisp light-mode counterparts.
- **Shape Language:** 20–28 px rounded cards, pill filter chips, 16 px inputs/buttons, bento-grid shopkeeper dashboard.

## 2. Color Tokens
### Dark Palette (Primary)
- `bgPrimary`: `#0B1220` (Midnight Showroom)
- `surfaceCard`: `#151E2E` (Carbon Graphite)
- `surfaceElevated`: `#1C2738` (Brushed Slate)
- `borderSubtle`: `#2A3850`
- `textPrimary`: `#F1F5F9`
- `textSecondary`: `#94A3B8`

### Light Palette
- `bgPrimary`: `#F8FAFC`
- `surfaceCard`: `#FFFFFF`
- `surfaceElevated`: `#F1F5F9`
- `borderSubtle`: `#E2E8F0`
- `textPrimary`: `#0F172A`
- `textSecondary`: `#64748B`

### Brand & Semantic Accents
- `brandNavy`: `#0F172A` (Primary / headers / navigation)
- `accentPrimary`: `#FF6B1A` (Electric Amber-Orange)
- `accentPressed`: `#EA580C` (Pressed CTA)
- `accentSoft`: `#FFF1E8` (Tinted surfaces)
- `success`: `#16A34A`
- `warning`: `#F59E0B`
- `error`: `#DC2626`
- `info`: `#2563EB`

## 3. Typography
- **Headings / Display:** `Plus Jakarta Sans` (Bold / SemiBold, tight tracking)
- **Body / UI / Tabular Numbers:** `Inter` (`FontFeature.tabularFigures()` for prices, stock, and invoices)
- **Accessibility:** Supports dynamic text scaling up to 130% (verified at 320 dp width), WCAG AA contrast, and minimum 48x48 dp touch targets.

## 4. Spacing, Radius & Motion
- **Spacing Scale:** `4, 8, 12, 16, 20, 24, 32, 40, 48, 64` px
- **Radius Scale:** `14` (buttons/inputs/small cards), `20` (cards), `26` (featured cards), `28` (sheet top), `999` (pills/chips)
- **Motion Durations:**
  - Micro-interaction: `150ms` (`Curves.easeOutCubic`)
  - Screen / shared-axis transition: `250ms` (`Curves.easeInOutCubicEmphasized`)
  - Editorial / counter reveal: `400–550ms` (`Curves.easeOutQuart`)

## 5. Mandatory Screen States
Every screen implements:
1. **Loading:** Shimmer skeleton matching final layout (`ShimmerList` / `ShimmerGrid`).
2. **Empty:** Friendly icon + title + action CTA (`EmptyState`).
3. **Error:** Clear error summary + Retry button (`ErrorState`).
4. **Offline:** Non-intrusive offline banner + live WebSocket connection status indicator (`green` live / `amber` reconnecting / `grey` offline).
