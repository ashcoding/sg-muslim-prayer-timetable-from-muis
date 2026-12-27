"""Tests for the SG Muslim Prayer Timetable from MUIS coordinator."""
import datetime
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from custom_components.sg_muslim_prayer_timetable_from_muis.const import (
    CONF_COLLECTION_ID,
    CONF_CUSTOM_DATASET_ID,
    KNOWN_YEAR_DATASETS,
)
from custom_components.sg_muslim_prayer_timetable_from_muis.coordinator import MuslimPrayerCoordinator


def _make_entry(collection_id: str = "2312", custom_dataset_id: str = "") -> MagicMock:
    entry = MagicMock()
    entry.entry_id = "test_entry"
    entry.data = {CONF_COLLECTION_ID: collection_id}
    entry.options = {CONF_CUSTOM_DATASET_ID: custom_dataset_id} if custom_dataset_id else {}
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


class _FakeResponse:
    def __init__(self, status: int, payload: dict):
        self.status = status
        self._payload = payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def json(self):
        return self._payload


class _FakeSession:
    def __init__(self, responses: dict[str, _FakeResponse]):
        self._responses = responses

    def get(self, url: str, timeout: int = 10):
        return self._responses[url]


@pytest.mark.asyncio
async def test_resolve_dataset_id_falls_back_to_known_2027() -> None:
    """When Collection 2312 has no 2027 child dataset, fall back to KNOWN_YEAR_DATASETS[2027]."""
    hass = MagicMock()
    coordinator = MuslimPrayerCoordinator(hass, _make_entry())
    session = _FakeSession({
        "https://api-production.data.gov.sg/v2/public/api/collections/2312/metadata": _FakeResponse(
            200, {"data": {"collectionMetadata": {"childDatasets": ["d_2026_only"]}}}
        ),
        "https://api-production.data.gov.sg/v2/public/api/datasets/d_2026_only/metadata": _FakeResponse(
            200, {"data": {"name": "Muslim Prayer Timetable 2026"}}
        ),
    })

    resolved = await coordinator._resolve_dataset_id(session, 2027)
    assert resolved == KNOWN_YEAR_DATASETS[2027]


@pytest.mark.asyncio
async def test_resolve_dataset_id_uses_custom_dataset_option() -> None:
    """User-configured custom standalone dataset ID is used when its title matches the year."""
    hass = MagicMock()
    coordinator = MuslimPrayerCoordinator(
        hass, _make_entry(custom_dataset_id="d_custom_2028")
    )
    session = _FakeSession({
        "https://api-production.data.gov.sg/v2/public/api/collections/2312/metadata": _FakeResponse(
            200, {"data": {"collectionMetadata": {"childDatasets": []}}}
        ),
        "https://api-production.data.gov.sg/v2/public/api/datasets/d_custom_2028/metadata": _FakeResponse(
            200, {"data": {"name": "Muslim Prayer Timetable 2028"}}
        ),
    })

    assert await coordinator._resolve_dataset_id(session, 2028) == "d_custom_2028"
    assert await coordinator._resolve_dataset_id(session, 2029) is None
