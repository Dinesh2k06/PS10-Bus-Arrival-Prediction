# Frontend Architecture (`E3.4`)

## Application Routes
- `/` (`app/page.tsx`): System connectivity & readiness landing page.
- `/login` (`app/login/page.tsx`): Two-column desktop / single-column mobile sign-in with `PS10 Transit` branding, show/hide password, and Zod + React Hook Form validation.
- `/parent` (`app/parent/page.tsx`): Mobile-first Parent Portal (`ParentAppShell`, `ParentArrivalCard`, `SmartJourneyView`, `LiveBusMap`, `ParentNotificationCentre`, `JourneyAssistantPanel`, and Profile/Privacy).
- `/admin` (`app/admin/page.tsx`): Desktop-first Control Centre (`AdminAppShell`, `AdminFleetMap`, `SmartJourneyView`, `HorizontalComparisonChart`, Schedule Calibration Preview/Approval, Events & Outbox).
- `/admin/simulator` (`app/admin/simulator/page.tsx`): 5-bus interactive GPS simulator and 7 repeatable demonstration scenarios with `ConfirmationDialog` override protection.

## State & Real-Time Architecture
- **TanStack Query**: Caches REST responses; `Providers` clears queries on `onSessionExpired` and redirects to `/login`.
- **Single-Flight Auth (`api-client.ts`)**: Shared `inFlightRefresh` promise prevents concurrent 401 refresh races.
- **SSE (`parent/page.tsx`)**: Scoped to the selected child's active `trip_id` with `state_revision` and `observation_timestamp` monotonic guards.
