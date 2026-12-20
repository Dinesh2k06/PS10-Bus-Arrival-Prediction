# E2 Verification & Responsive Checklist

1. **Login (`/login`):** Verify email/password validation, password visibility toggle, HTTP-only cookie login, and role redirect (`/parent` vs `/admin`).
2. **Responsive Viewports (`360px`, `390px`, `768px`, `1024px`, `1440px`):** Verify zero horizontal overflow, bottom navigation on `< 768px`, top navigation on `>= 768px`, readable `HH:MM:SS` countdown, and clean Tamil text wrapping (`தமிழ்` toggle).
3. **Child Switching:** Switch between students for `parent1@ps10-demo.example` and verify stale telemetry/SSE state resets cleanly.
4. **Animation & Outage Freeze:** Start `BUS-01` in `/admin/simulator`, observe smooth `SmartJourneyView` bus marker transition, disconnect GPS, and verify the marker freezes at `"Last known"` after 30s.
5. **Notifications & Profile:** Mark notifications as read, switch language, submit/view deletion requests, and sign out securely.
