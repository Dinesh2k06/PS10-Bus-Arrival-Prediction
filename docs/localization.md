# English & Tamil Localization (`E3.4`)

## Coverage (`frontend/src/lib/i18n.ts`)
- Centralized `DICT.en` and `DICT.ta` dictionaries covering navigation, arrival hero card, Smart Journey View, Live Map fallbacks, Journey Assistant templates (`localizeAssistantMessage`), notification headings, all 9 notification type badges (`TRIP_STARTED`, `GET_READY`, `PROCEED_TO_STOP`, `BUS_NEARBY`, `DELAY`, `ARRIVAL`, `STOP_PASSED_UNCONFIRMED`, `SCHOOL_ARRIVAL`, `COMPLETION`), date grouping (`Today` / `Earlier`), and profile/settings.
- Identifiers (`student_names`, `bus_code`, `route_code`) are preserved untranslated.
- Legacy stored notification message strings generated prior to structured templates remain in their original stored English text to preserve historical records without data migration.
