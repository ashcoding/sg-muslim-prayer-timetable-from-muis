"""Tests for the SG Muslim Prayer Timetable from MUIS coordinator."""
import datetime
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from custom_components.sg_muslim_prayer_timetable_from_muis.const import CONF_COLLECTION_ID
from custom_components.sg_muslim_prayer_timetable_from_muis.coordinator import MuslimPrayerCoordinator


def _make_entry(collection_id: str = "2312") -> MagicMock:
    entry = MagicMock()
    entry.entry_id = "test_entry"
    entry.data = {CONF_COLLECTION_ID: collection_id}
    entry.async_on_unload = MagicMock()
    return entry


@pytest.mark.asyncio
async def test_periodic_listener_registered_for_unload() -> None:
    """Ensure the 2-hourly listener unsubscribe callback is registered via entry.async_on_unload."""
    hass = MagicMock()
    entry = _make_entry()
    coordinator = MuslimPrayerCoordinator(hass, entry)
    unsub = MagicMock()

    with (
        patch.object(coordinator, "async_load_current_year_data", new=AsyncMock()),
        patch.object(coordinator, "async_periodic_check", new=AsyncMock()),
        patch(
            "custom_components.sg_muslim_prayer_timetable_from_muis.coordinator.async_track_time_interval",
            return_value=unsub,
        ),
    ):
        await coordinator.async_setup()

    entry.async_on_unload.assert_called_once_with(unsub)


@pytest.mark.asyncio
async def test_year_rollover_promotes_preloaded_next_year_data() -> None:
    """On Jan 1, preloaded next_year_data is promoted to data without waiting for restart."""
    hass = MagicMock()
    entry = _make_entry()
    coordinator = MuslimPrayerCoordinator(hass, entry)

    coordinator.data = [{"Date": "2026-12-31", "Subuh": "05:45"}]
    coordinator.data_year = 2026
    coordinator.next_year_data = [{"Date": "2027-01-01", "Subuh": "05:46"}]
    coordinator.next_year_data_year = 2027

    fake_now = datetime.datetime(2027, 1, 1, 0, 5)
    with patch(
        "custom_components.sg_muslim_prayer_timetable_from_muis.coordinator.dt_util.now",
        return_value=fake_now,
    ):
        await coordinator.async_periodic_check(fake_now)

        assert coordinator.data_year == 2027
        assert coordinator.data == [{"Date": "2027-01-01", "Subuh": "05:46"}]
        assert coordinator.next_year_data == []
        assert coordinator.next_year_data_year is None
        assert coordinator.get_schedule_for_date("2027-01-01") == {
            "Date": "2027-01-01",
            "Subuh": "05:46",
        }


@pytest.mark.asyncio
async def test_year_rollover_reloads_when_next_year_not_preloaded() -> None:
    """On Jan 1 without preloaded data, stale data is cleared and current year is reloaded."""
    hass = MagicMock()
    entry = _make_entry()
    coordinator = MuslimPrayerCoordinator(hass, entry)

    coordinator.data = [{"Date": "2026-12-31", "Subuh": "05:45"}]
    coordinator.data_year = 2026

    fake_now = datetime.datetime(2027, 1, 1, 2, 0)
    with (
        patch(
            "custom_components.sg_muslim_prayer_timetable_from_muis.coordinator.dt_util.now",
            return_value=fake_now,
        ),
        patch.object(
            coordinator, "async_load_current_year_data", new=AsyncMock()
        ) as mock_load,
    ):
        await coordinator.async_periodic_check(fake_now)

    mock_load.assert_awaited_once()


def test_set_fetch_failed_ignores_next_year() -> None:
    """Next-year prefetch failure should not overwrite current year's sync_status."""
    hass = MagicMock()
    entry = _make_entry()
    coordinator = MuslimPrayerCoordinator(hass, entry)
    coordinator.sync_status = "success"

    fake_now = datetime.datetime(2026, 11, 29, 13, 0)
    with patch(
        "custom_components.sg_muslim_prayer_timetable_from_muis.coordinator.dt_util.now",
        return_value=fake_now,
    ):
        coordinator._set_fetch_failed(2027)
        assert coordinator.sync_status == "success"

        coordinator._set_fetch_failed(2026)
        assert coordinator.sync_status == "failed"


def test_validate_records_detects_schema_changes() -> None:
    """_validate_records returns None for valid records and an error for missing fields."""
    hass = MagicMock()
    coordinator = MuslimPrayerCoordinator(hass, _make_entry())

    valid = [{
        "Date": "2027-01-01",
        "Subuh": "05:46",
        "Syuruk": "07:08",
        "Zohor": "13:11",
        "Asar": "16:33",
        "Maghrib": "19:08",
        "Isyak": "20:22",
    }]
    assert coordinator._validate_records(valid) is None

    missing_cols = [{"Date": "2027-01-01", "Subuh": "05:46"}]
    err = coordinator._validate_records(missing_cols)
    assert err is not None
    assert "Missing expected fields" in err

    bad_date = [{**valid[0], "Date": "01/01/2027"}]
    err_date = coordinator._validate_records(bad_date)
    assert err_date is not None
    assert "Unexpected Date format" in err_date


def test_report_and_clear_schema_issue() -> None:
    """Reporting a schema issue creates a Repairs issue and clearing deletes it."""
    hass = MagicMock()
    coordinator = MuslimPrayerCoordinator(hass, _make_entry())

    with patch(
        "custom_components.sg_muslim_prayer_timetable_from_muis.coordinator.ir"
    ) as mock_ir:
        coordinator._report_schema_issue(2027, "Missing expected fields: Zohor")
        assert coordinator.sync_status == "schema_changed"
        assert coordinator.schema_error == "Missing expected fields: Zohor"
        mock_ir.async_create_issue.assert_called_once()

        coordinator._clear_schema_issue()
        assert coordinator.schema_error is None
        mock_ir.async_delete_issue.assert_called_once()
