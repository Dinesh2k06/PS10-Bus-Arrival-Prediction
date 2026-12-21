# Light & Dark Theme System (`E3.4`)

## Implementation
- **CSS Variables (`globals.css`)**: Centralized `:root` and `.dark` tokens with Tailwind v4 `@custom-variant dark (&:where(.dark, .dark *));`.
- **No-Flash Pre-Hydration (`layout.tsx`)**: Inline `THEME_INIT_SCRIPT` reads `localStorage.getItem("ps10_theme")` (`light` | `dark` | `system`) before first paint, paired with `suppressHydrationWarning` on `<html>`.
- **Provider & Toggle (`ThemeProvider.tsx`, `ThemeToggle.tsx`)**: Supports Light, Dark, and OS System preference without storing any authentication data.
