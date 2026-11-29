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

    fake_today = datetime.date(2027, 1, 1)
    with patch(
        "custom_components.sg_muslim_prayer_timetable_from_muis.coordinator.datetime"
    ) as mock_dt:
        mock_dt.date.today.return_value = fake_today
        mock_dt.datetime.now.return_value = datetime.datetime(2027, 1, 1, 0, 5)
        await coordinator.async_periodic_check(datetime.datetime(2027, 1, 1, 0, 5))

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

    fake_today = datetime.date(2027, 1, 1)
    with (
        patch(
            "custom_components.sg_muslim_prayer_timetable_from_muis.coordinator.datetime"
        ) as mock_dt,
        patch.object(
            coordinator, "async_load_current_year_data", new=AsyncMock()
        ) as mock_load,
    ):
        mock_dt.date.today.return_value = fake_today
        mock_dt.datetime.now.return_value = datetime.datetime(2027, 1, 1, 2, 0)
        await coordinator.async_periodic_check(datetime.datetime(2027, 1, 1, 2, 0))

    mock_load.assert_awaited_once()
