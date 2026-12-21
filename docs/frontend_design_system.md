# PS10 Transit – Frontend Design System (`E3.4`)

## 60-30-10 Colour System
- **60% Dominant**: `#F8FAFC` (Soft Slate White) for light backgrounds; `#0B1220` in dark mode.
- **30% Secondary**: `#163D91` (Professional Deep Blue) for branded hero/sidebar panels and structural hierarchy.
- **10% Accent**: `#2563EB` (Interactive Blue) in light mode and `#60A5FA` in dark mode for primary actions, active tabs, and progress bars.
- **Supporting Neutrals**: `#FFFFFF` / `#111C2E` surface, `#0F172A` / `#F1F5F9` primary text, `#64748B` / `#94A3B8` secondary text, `#E2E8F0` / `#29384D` borders.
- **Semantic Colours**: Success `#16A34A`, Warning `#D97706`, Error `#DC2626`, Info `#2563EB` — always paired with Lucide icons and text labels.

## Branding (`Ps10Logo.tsx` & `favicon.svg`)
- Display name: **PS10 Transit** · *Smarter Journeys. Safer Connections.*
- Vector bus & signal mark supporting light, dark, and inverted (`#163D91`) surfaces.

## Shared Primitives (`frontend/src/components/ui.tsx`)
`Button`, `IconButton`, `Card`, `MetricCard`, `PageHeader`, `SectionHeader`, `SearchInput`, `ConfirmationDialog`, `StatusBadge`, `SkeletonBlock`, `EmptyState`, `ErrorBanner`, plus `ToastProvider.tsx` (`success`, `info`, `warning`, `error`).
