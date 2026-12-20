# Stage E3 Admin UI Design – Intelligent Transportation Control Centre

## Design System
The Admin Control Centre reuses the E2 visual identity for consistency across parent and administrator portals:
- **Primary Blue**: `#2563EB`
- **Deep Blue**: `#163D91`
- **Background**: `#F8FAFC`
- **Surface**: `#FFFFFF`
- **Text**: `#0F172A` / `#64748B`
- **Semantic Statuses**: Success `#16A34A`, Warning `#D97706`, Error `#DC2626`
- **Icons**: Lucide React icons

## Responsive Shell (`AdminAppShell.tsx`)
- **Desktop**: Collapsible left sidebar with section navigation (`Fleet & Live Map`, `Trips & Operations`, `Routes & Schedules`, `Students & Privacy`, `AI & Model Monitor`, `Events & Outbox`) and link to `/admin/simulator`.
- **Mobile**: Compact header with accessible slide-over navigation drawer.
- **Header Controls**: Live Asia/Kolkata (`IST`) clock, signed-in administrator email, school-scoped RLS badge, and secure logout.

## Confirmation & Safety
Destructive or exceptional actions—such as cancelling an active trip or overriding an active bus when launching a demonstration scenario—require explicit confirmation dialogs before submission.
