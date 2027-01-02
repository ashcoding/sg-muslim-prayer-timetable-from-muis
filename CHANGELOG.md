# Changelog

All notable changes to this project will be documented in this file.

## [1.0.0.202701021601] - 2027-01-02
### Added
- Added automatic GitHub fallback to `ashcoding/sg-muis-prayer-data` (`Year/{year}/SG-MUIS-Prayer-Time-{year}.json`) whenever `data.gov.sg` does not have a year's dataset (including future years like 2028+).
- Added `sensor.sg_muis_hijri_date` exposing today's official MUIS Hijri date (`hijri_day`, `hijri_month`, `hijri_year`, `special_date`) from `Islamic-Calendar/{year}/SG-MUIS-Islamic-Calendar-{year}.json`.
- Added `sensor.sg_muis_next_islamic_event` exposing today's or the next upcoming MUIS Key Islamic Event (`date`, `hijri_date`, `days_until`, `is_today`, `events`) from `Islamic-Dates/{year}/SG-MUIS-Islamic-Dates-{year}.json`.
- Anchored all date/time lookups strictly to **Singapore Time (`UTC+8`, `Asia/Singapore`)** and documented this in `README.md`, translations, and sensor attributes.
- Added `data_source`, `has_islamic_calendar`, `has_islamic_dates`, and `timezone` attributes to `sensor.sg_muis_last_sync`.

### Fixed
- Preload cached next-year datasets in November as well as December on startup, and update `last_sync_success` when promoting preloaded next-year data on January 1.

## [1.0.0.202612270902] - 2026-12-27
### Added
- Added fallback standalone dataset lookup (`KNOWN_YEAR_DATASETS`) for years published outside Collection `2312` on `data.gov.sg`, including the standalone 2027 timetable (`d_834d4037a006fcf90d5793012bf67ba9`).
- Added an Options Flow (**Configure**) allowing users to optionally specify a custom standalone dataset ID (`d_...`) for future years without waiting for an integration update.
- Added coordinator unit tests for standalone dataset fallback and custom dataset ID options.

## [1.0.0.202611291331] - 2026-11-29
### Fixed
- Resized `brand/icon.png` to 256x256 and preserved the 512x512 asset as `brand/icon@2x.png` to satisfy Hassfest brand image checks.

## [1.0.0.202611291311] - 2026-11-29
### Fixed
- Prevented next-year schedule prefetch failures in November/December from overwriting `sync_status` to `failed`.
- Standardized coordinator and status sensor date/time checks on `dt_util.now()` so Home Assistant's configured timezone is used even on UTC hosts.
- Updated coordinator unit tests to cover `dt_util.now()` and next-year prefetch failure handling.

## [1.0.0.202611291237] - 2026-11-29
### Fixed
- Fixed year rollover in `MuslimPrayerCoordinator` so preloaded next-year schedules are promoted on January 1 and stale previous-year data triggers a reload.
- Registered the 2-hourly periodic listener with `entry.async_on_unload(...)` so it is cleanly removed when the config entry unloads.
- Fixed automation trigger examples in `README.md` (`trigger: time` + `at:`) and removed the stale Resource ID reference in the installation steps.

### Added
- Added coordinator unit tests for year rollover and unload listener cleanup (`tests/test_coordinator.py`).

## [1.0.0.202608252030] - 2026-08-25
### Added
- Packaged local brand assets (`icon.png` and `logo.png`) inside the custom component to satisfy HACS Action validation requirements.
- Refined configuration description translations to remove prohibited raw URLs.
- Alphabetized `manifest.json` keys to conform to Hassfest layout rules.

## [1.0.0.202608231225] - 2026-08-23
### Added
- Initial release of **SG Muslim Prayer Timetable from MUIS** custom integration.
- Year-grouped offline local caching (`muslim_prayers_{year}.json`).
- Collection-based metadata scan to resolve dataset links.
- Smart November/December check for next year's schedule.
- Timestamp entities with prefix `sg_muis_` and next-occurrence rolling logic.
- Config flow UI for custom Collection IDs.

