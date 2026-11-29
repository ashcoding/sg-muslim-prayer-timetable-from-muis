# Changelog

All notable changes to this project will be documented in this file.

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

