# MotoSpare 2026 Design System

## 1. Visual Direction
- **Aesthetic:** Precision automotive engineering — dark-first graphite surfaces paired with electric amber/orange performance accents and crisp light-mode counterparts.
- **Shape Language:** 20–28 px rounded cards, pill filter chips, 16 px inputs/buttons, bento-grid shopkeeper dashboard.

## 2. Color Tokens
### Dark Palette (Primary)
- `bgPrimary`: `#0F1115` (Deep Asphalt)
- `surfaceCard`: `#181B22` (Carbon Graphite)
- `surfaceElevated`: `#222731` (Brushed Slate)
- `borderSubtle`: `#2E3440`
- `textPrimary`: `#F4F6F9`
- `textSecondary`: `#9CA3AF`

### Light Palette
- `bgPrimary`: `#F6F7F9`
- `surfaceCard`: `#FFFFFF`
- `surfaceElevated`: `#EEF1F5`
- `borderSubtle`: `#E2E8F0`
- `textPrimary`: `#111827`
- `textSecondary`: `#4B5563`

### Brand & Semantic Accents
- `accentPrimary`: `#FF6B1A` (Electric Amber-Orange)
- `accentSecondary`: `#FF9F43` (Warm Ignition Amber)
- `success`: `#10B981`
- `warning`: `#F59E0B`
- `error`: `#EF4444`
- `info`: `#3B82F6`

## 3. Typography
- **Headings / Display:** `Sora` (Bold / SemiBold, tight tracking)
- **Body / UI / Tabular Numbers:** `Inter` (`fontFeatures: [FontFeature.tabularFigures()]` for prices, stock, and invoices)
- **Accessibility:** Supports dynamic text scaling up to 200%, WCAG AA contrast, and minimum 48x48 dp touch targets.

## 4. Spacing, Radius & Motion
- **Spacing Scale:** `4, 8, 12, 16, 20, 24, 32` px
- **Radius Scale:** `12` (chips/badges), `16` (buttons/inputs), `20` (cards), `24` (sheets/featured), `28` (hero/bento)
- **Motion Durations:**
  - Micro-interaction: `150ms` (`Curves.easeOutCubic`)
  - Screen / Shared-axis transition: `280ms` (`Curves.easeInOutCubicEmphasized`)
  - Counter / Chart reveal: `550ms` (`Curves.easeOutQuart`)

## 5. Mandatory Screen States
Every screen implements:
1. **Loading:** Shimmer skeleton matching final layout (`ShimmerList` / `ShimmerGrid`).
2. **Empty:** Friendly icon + title + action CTA (`EmptyState`).
3. **Error:** Clear error summary + Retry button (`ErrorState`).
4. **Offline:** Non-intrusive offline banner + live WebSocket connection status indicator (`green` live / `amber` reconnecting / `grey` offline).
