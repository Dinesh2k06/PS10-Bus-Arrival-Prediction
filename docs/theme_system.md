# Light & Dark Theme System (`E3.4` & `E3.4.1`)

## Implementation
- **CSS Variables (`globals.css`)**: Centralized `:root` and `.dark` tokens with Tailwind v4 `@custom-variant dark (&:where(.dark, .dark *));`.
  - Light: background `#F8FAFC`, surface `#FFFFFF`, elevated `#F1F5F9`, primary text `#0F172A`, secondary text `#475569`, muted `#64748B`, border `#E2E8F0`, brand `#163D91`, accent `#2563EB`.
  - Dark: background `#0B1220`, surface `#111C2E`, elevated `#18263B`, primary text `#F1F5F9`, secondary text `#CBD5E1`, muted `#94A3B8`, border `#29384D`, accent text `#60A5FA`, primary action `#2563EB`.
- **No-Flash Pre-Hydration (`layout.tsx`)**: Inline `THEME_INIT_SCRIPT` reads `localStorage.getItem("ps10_theme")` (`light` | `dark` | `system`) before first paint, paired with `suppressHydrationWarning` on `<html>`.
- **Provider & Toggle (`ThemeProvider.tsx`, `ThemeToggle.tsx`)**: Supports Light, Dark, and OS System preference without storing any authentication data.
- **E3.4.1 Contrast Fixes**: Added full `dark:` surface, text, input, button, table, and badge variants across `ParentArrivalCard.tsx`, `JourneyAssistantPanel.tsx`, `SmartJourneyView.tsx`, `ParentNotificationCentre.tsx`, `parent/page.tsx`, `admin/page.tsx`, `admin/simulator/page.tsx`, `LiveBusMap.tsx`, `AdminFleetMap.tsx`, and Leaflet popup/zoom CSS in `globals.css`.
