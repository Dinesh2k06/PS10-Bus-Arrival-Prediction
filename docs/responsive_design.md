# Responsive Design (`E3.4`)

- **Mobile-First Parent Portal**: Compact top header + fixed bottom navigation (`min-h-[56px]` touch targets, `env(safe-area-inset-bottom)`) below `md`, transitioning to horizontal top navigation on desktop.
- **Desktop-First Admin Control Centre**: Collapsible sidebar (`w-64` / `w-16`) above `md`, slide-over drawer on mobile, responsive metric grids (`grid-cols-2` → `lg:grid-cols-5`), and intentional horizontal table scrolling (`overflow-x-auto`).
- **Login & Landing**: Two-column branded split on `lg:` (`lg:grid-cols-12`) collapsing cleanly to single-column mobile.
