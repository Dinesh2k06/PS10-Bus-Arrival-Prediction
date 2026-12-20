# E2 Parent UI Design System

## Color Palette & Tokens (`frontend/src/components/ui.tsx`)
- **Primary:** `#2563EB` | **Deep Blue:** `#163D91`
- **Background:** `#F8FAFC` | **Surface:** `#FFFFFF`
- **Text:** `#0F172A` | **Secondary Text:** `#64748B`
- **Semantic:** Success `#16A34A`, Warning `#D97706`, Error `#DC2626`

## Components & Accessibility
- Reusable primitives: `Button`, `Card`, `StatusBadge` (always pairs Lucide icon + text label, never color alone), `SkeletonBlock`, `EmptyState`, `ErrorBanner`.
- Responsive shell (`ParentAppShell.tsx`): sticky top header + tab navigation on desktop (`md:flex`), fixed touch-friendly bottom navigation (`min-h-[56px]`) on mobile (`md:hidden`).
- Keyboard focus rings (`focus-visible:ring-2 focus-visible:ring-[#2563EB]`), `aria-live="off"` on 1-second countdown & clock ticks to avoid screen-reader spam, and offline-safe system fonts (`font-sans`).

## Known Schedule Limitation (Depot-to-Stop-1)
Morning depot-to-Stop-1 distances vary across routes (`5.48 km` on `RT-03` up to `14.87 km` on `RT-02`), so a uniform 10-minute `07:05 -> 07:15 IST` window is tight for longer corridors (`RT-02`, `RT-04`). Route-specific schedule calibration is deferred as a separate operational enhancement without altering V2 model artifacts.
