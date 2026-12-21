# Accessibility Practices (`E3.4`)

- **Skip-to-Content**: `layout.tsx` includes a keyboard-focusable `Skip to main content` link targeting `#main-content` across all pages.
- **Focus & Keyboard**: Global `:focus-visible` `2px` ring (`var(--brand-accent)`), `ConfirmationDialog` with `role="dialog"`, `aria-modal="true"`, and `Escape`-key dismissal.
- **Semantic Status**: Status badges, arrival states, and notifications always pair colour with Lucide icons and text labels.
- **Accessible Charts & Live Regions**: `AiEvaluationCharts.tsx` uses `role="img"` with full `aria-label` metric summaries; `ToastProvider.tsx` uses `aria-live="polite"`, while per-second clocks use `aria-live="off"` to avoid screen-reader spam.
- *Note:* Automated WCAG static checks (`eslint-plugin-jsx-a11y` via `next lint`) passed; full manual screen-reader auditing remains recommended before production deployment.
