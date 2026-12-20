# English & Tamil Localization (E2)

- Implemented in `frontend/src/lib/i18n.ts` (`DICT["en"]` and `DICT["ta"]`) with `Locale = "en" | "ta"` persisted in `localStorage` under `ps10_locale` (no authentication tokens are stored in `localStorage`).
- Covers navigation, arrival hero card statuses, journey summary cards, Smart Journey View labels, Journey Assistant messages (mapped from backend `message_key`), quick-question buttons, notifications, profile/deletion workflow, and loading/error states.
- Preserves proper nouns (`BUS-01`, route codes, stop names) where translation is inappropriate.
