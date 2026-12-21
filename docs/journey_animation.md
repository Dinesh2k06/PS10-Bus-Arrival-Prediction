# Smart Journey Animation & Motion Safety (`E3.4`)

- **Verified-Only Interpolation (`SmartJourneyView.tsx`)**: Smooth `requestAnimationFrame` cubic ease-out (`850ms`) transitions the bus marker strictly between verified GPS route distances (`distance_travelled_m`).
- **Outage & Reconnect Safety**: Stale/extended-outage GPS freezes the marker at its last verified position (`bg-[#D97706]`); reconnect jumps exceeding `3,000m` snap cleanly rather than animating misleading long-distance travel.
- **Reduced Motion (`globals.css`)**: `@media (prefers-reduced-motion: reduce)` collapses transitions and animations to `0.01ms` across the entire app.
