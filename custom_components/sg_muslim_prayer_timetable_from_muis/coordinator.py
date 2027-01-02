import logging
from datetime import timedelta
import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.storage import Store
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .const import (
    DOMAIN,
    CONF_COLLECTION_ID,
    CONF_CUSTOM_DATASET_ID,
    KNOWN_YEAR_DATASETS,
    GITHUB_PRAYER_URL_TEMPLATE,
    GITHUB_ISLAMIC_CALENDAR_URL_TEMPLATE,
    GITHUB_ISLAMIC_DATES_URL_TEMPLATE,
    SGT,
)

_LOGGER = logging.getLogger(__name__)


def _now_sgt():
    """Return current datetime anchored to Singapore Time (UTC+8)."""
    now = dt_util.now()
    return now.astimezone(SGT) if now.tzinfo is not None else now.replace(tzinfo=SGT)


class MuslimPrayerCoordinator:
    """Manage fetching and caching SG Muslim Prayer Timetable & Islamic Dates from MUIS (UTC+8)."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry):
        self.hass = hass
        self.entry = entry
        self.collection_id = entry.data.get(CONF_COLLECTION_ID)
        options = getattr(entry, "options", None) or {}
        self.custom_dataset_id = (options.get(CONF_CUSTOM_DATASET_ID) or "").strip() or None

        # Prayer timetable state
        self.data: list[dict] = []
        self.data_year: int | None = None
        self.data_source: str | None = None
        self.next_year_data: list[dict] = []
        self.next_year_data_year: int | None = None
        self.next_year_last_sync: str | None = None
        self.next_year_data_source: str | None = None

        # Daily Islamic calendar (Gregorian -> Hijri + special_date)
        self.islamic_calendar: list[dict] = []
        self.islamic_calendar_year: int | None = None
        self.next_year_islamic_calendar: list[dict] = []
        self.next_year_islamic_calendar_year: int | None = None

        # Key Islamic dates (events & Hijri month starts)
        self.islamic_dates: list[dict] = []
        self.islamic_dates_year: int | None = None
        self.next_year_islamic_dates: list[dict] = []
        self.next_year_islamic_dates_year: int | None = None

        self.last_sync_success: str | None = None
        self.sync_status = "initial"
        self._periodic_listener = None
        self._last_next_year_check = None

    async def async_setup(self):
        """Set up the coordinator."""
        await self.async_load_current_year_data()

        self._periodic_listener = async_track_time_interval(
            self.hass, self.async_periodic_check, timedelta(hours=2)
        )
        self.entry.async_on_unload(self._periodic_listener)

        await self.async_periodic_check(_now_sgt())

    def _get_store(self, year: int) -> Store:
        """Get the prayer timetable storage helper for a specific year."""
        return Store(self.hass, 1, f"muslim_prayers_{year}")

    def _get_islamic_calendar_store(self, year: int) -> Store:
        """Get the daily Islamic calendar storage helper for a specific year."""
        return Store(self.hass, 1, f"muslim_islamic_calendar_{year}")

    def _get_islamic_dates_store(self, year: int) -> Store:
        """Get the Key Islamic Dates storage helper for a specific year."""
        return Store(self.hass, 1, f"muslim_islamic_dates_{year}")

    def _set_fetch_failed(self, year: int) -> None:
        """Only mark sync_status as failed when fetching the current year fails."""
        if year == _now_sgt().year:
            self.sync_status = "failed"

    async def async_load_current_year_data(self):
        """Load current year's prayer times & Islamic dates from cache, or fetch if missing."""
        today = _now_sgt().date()
        current_year = today.year

        # 1. Prayer timetable for current year
        store = self._get_store(current_year)
        cached_data = await store.async_load()
        if cached_data:
            _LOGGER.info("Loaded cached Muslim Prayer times for %s", current_year)
            self.data = cached_data.get("records", [])
            self.data_year = current_year
            self.last_sync_success = cached_data.get("last_sync")
            self.data_source = cached_data.get("source", "data.gov.sg")
            self.sync_status = "success"
        else:
            _LOGGER.warning("No cache found for %s. Fetching from API...", current_year)
            await self.async_fetch_individual_year(current_year)

        # 2. Islamic calendar & Key Islamic dates for current year
        await self._load_or_fetch_islamic_data(current_year)

        # 3. Preload next year's caches in November/December if already on disk
        if today.month in (11, 12):
            next_year = current_year + 1
            next_year_cache = await self._get_store(next_year).async_load()
            if next_year_cache:
                self.next_year_data = next_year_cache.get("records", [])
                self.next_year_data_year = next_year
                self.next_year_last_sync = next_year_cache.get("last_sync")
                self.next_year_data_source = next_year_cache.get("source", "data.gov.sg")
                _LOGGER.info("Preloaded next year's cached prayer times for %s", next_year)

            next_cal_cache = await self._get_islamic_calendar_store(next_year).async_load()
            if next_cal_cache:
                self.next_year_islamic_calendar = next_cal_cache.get("days", [])
                self.next_year_islamic_calendar_year = next_year

            next_dates_cache = await self._get_islamic_dates_store(next_year).async_load()
            if next_dates_cache:
                self.next_year_islamic_dates = next_dates_cache.get("events", [])
                self.next_year_islamic_dates_year = next_year

    async def _load_or_fetch_islamic_data(self, year: int) -> None:
        """Load cached Islamic calendar & Key Islamic dates for a year, fetching if missing."""
        current_year = _now_sgt().year

        cal_cache = await self._get_islamic_calendar_store(year).async_load()
        if cal_cache and cal_cache.get("days"):
            if year == current_year:
                self.islamic_calendar = cal_cache["days"]
                self.islamic_calendar_year = year
            elif year == current_year + 1:
                self.next_year_islamic_calendar = cal_cache["days"]
                self.next_year_islamic_calendar_year = year
        else:
            await self.async_fetch_islamic_calendar(year)

        dates_cache = await self._get_islamic_dates_store(year).async_load()
        if dates_cache and dates_cache.get("events"):
            if year == current_year:
                self.islamic_dates = dates_cache["events"]
                self.islamic_dates_year = year
            elif year == current_year + 1:
                self.next_year_islamic_dates = dates_cache["events"]
                self.next_year_islamic_dates_year = year
        else:
            await self.async_fetch_islamic_dates(year)

    async def _resolve_dataset_id(
        self, session: aiohttp.ClientSession, year: int
    ) -> str | None:
        """Resolve the data.gov.sg dataset ID for a given year.

        Order of precedence:
        1. Matching child dataset inside the configured Collection ID.
        2. Optional user-configured standalone Dataset ID (if its title matches the year).
        3. Known standalone dataset fallback map (KNOWN_YEAR_DATASETS).
        """
        collection_url = f"https://api-production.data.gov.sg/v2/public/api/collections/{self.collection_id}/metadata"
        _LOGGER.info(
            "Scanning collection %s for year %s schedule...", self.collection_id, year
        )

        # 1. Scan child datasets in collection
        try:
            async with session.get(collection_url, timeout=15) as response:
                if response.status == 200:
                    payload = await response.json()
                    child_datasets = (
                        payload.get("data", {})
                        .get("collectionMetadata", {})
                        .get("childDatasets", [])
                    )
                    for ds_id in child_datasets:
                        ds_meta_url = f"https://api-production.data.gov.sg/v2/public/api/datasets/{ds_id}/metadata"
                        async with session.get(ds_meta_url, timeout=10) as meta_res:
                            if meta_res.status != 200:
                                continue
                            meta_payload = await meta_res.json()
                            ds_name = meta_payload.get("data", {}).get("name", "")
                            if "consolidated" in ds_name.lower():
                                continue
                            if str(year) in ds_name:
                                _LOGGER.info(
                                    "Found matching dataset for %s: %s (%s)",
                                    year,
                                    ds_name,
                                    ds_id,
                                )
                                return ds_id
                else:
                    _LOGGER.warning(
                        "Failed to fetch collection metadata, status: %s",
                        response.status,
                    )
        except Exception as err:
            _LOGGER.warning(
                "Error scanning collection %s for year %s: %s",
                self.collection_id,
                year,
                err,
            )

        # 2. Check optional user-configured standalone dataset ID
        if self.custom_dataset_id:
            ds_meta_url = f"https://api-production.data.gov.sg/v2/public/api/datasets/{self.custom_dataset_id}/metadata"
            try:
                async with session.get(ds_meta_url, timeout=10) as meta_res:
                    if meta_res.status == 200:
                        meta_payload = await meta_res.json()
                        ds_name = meta_payload.get("data", {}).get("name", "")
                        if str(year) in ds_name:
                            _LOGGER.info(
                                "Using custom standalone dataset for %s: %s (%s)",
                                year,
                                ds_name,
                                self.custom_dataset_id,
                            )
                            return self.custom_dataset_id
            except Exception as err:
                _LOGGER.warning(
                    "Error checking custom dataset %s for year %s: %s",
                    self.custom_dataset_id,
                    year,
                    err,
                )

        # 3. Check known standalone dataset fallback map
        fallback_id = KNOWN_YEAR_DATASETS.get(year)
        if fallback_id:
            _LOGGER.info(
                "Using known standalone dataset fallback for %s: %s",
                year,
                fallback_id,
            )
            return fallback_id

        return None

    async def _fetch_prayer_records_from_github(
        self, session: aiohttp.ClientSession, year: int
    ) -> list[dict] | None:
        """Fallback: fetch prayer timetable JSON for `year` from ashcoding/sg-muis-prayer-data."""
        url = GITHUB_PRAYER_URL_TEMPLATE.format(year=year)
        _LOGGER.info("Trying GitHub fallback for %s prayer timetable: %s", year, url)
        try:
            async with session.get(url, timeout=15) as res:
                if res.status != 200:
                    _LOGGER.warning(
                        "GitHub fallback for %s returned status %s", year, res.status
                    )
                    return None
                payload = await res.json(content_type=None)
                if isinstance(payload, list) and payload:
                    return payload
                if isinstance(payload, dict) and payload.get("records"):
                    return payload["records"]
        except Exception as err:
            _LOGGER.warning("GitHub fallback failed for %s: %s", year, err)
        return None

    async def async_fetch_individual_year(self, year: int) -> bool:
        """Locate and cache a specific year's prayer timetable (data.gov.sg primary, GitHub fallback)."""
        try:
            async with aiohttp.ClientSession() as session:
                records: list[dict] | None = None
                source = "data.gov.sg"

                # 1. Try data.gov.sg primary (Collection 2312 -> custom option -> KNOWN_YEAR_DATASETS)
                target_resource_id = await self._resolve_dataset_id(session, year)
                if target_resource_id:
                    datastore_url = f"https://data.gov.sg/api/action/datastore_search?resource_id={target_resource_id}&limit=400"
                    try:
                        async with session.get(datastore_url, timeout=15) as ds_res:
                            if ds_res.status == 200:
                                ds_payload = await ds_res.json()
                                if ds_payload.get("success"):
                                    fetched = ds_payload.get("result", {}).get("records", [])
                                    if fetched:
                                        records = fetched
                            else:
                                _LOGGER.warning(
                                    "Failed to download data.gov.sg datastore %s (status %s)",
                                    target_resource_id,
                                    ds_res.status,
                                )
                    except Exception as err:
                        _LOGGER.warning(
                            "Error downloading data.gov.sg datastore %s: %s",
                            target_resource_id,
                            err,
                        )

                # 2. Fallback to ashcoding/sg-muis-prayer-data on GitHub
                if not records:
                    records = await self._fetch_prayer_records_from_github(session, year)
                    if records:
                        source = "github_fallback"

                if not records:
                    _LOGGER.warning(
                        "Could not find dataset for year %s on data.gov.sg or GitHub fallback",
                        year,
                    )
                    self._set_fetch_failed(year)
                    return False

                # Cache the records locally
                now_str = _now_sgt().isoformat()
                year_store = self._get_store(year)
                await year_store.async_save({
                    "records": records,
                    "last_sync": now_str,
                    "source": source,
                })

                current_year = _now_sgt().year
                if year == current_year:
                    self.data = records
                    self.data_year = year
                    self.last_sync_success = now_str
                    self.data_source = source
                    self.sync_status = "success"
                elif year == current_year + 1:
                    self.next_year_data = records
                    self.next_year_data_year = year
                    self.next_year_last_sync = now_str
                    self.next_year_data_source = source

                _LOGGER.info(
                    "Successfully fetched and cached %s records for year %s (source: %s)",
                    len(records),
                    year,
                    source,
                )
                return True

        except Exception as err:
            _LOGGER.error("Error fetching and caching individual year %s: %s", year, err)
            self._set_fetch_failed(year)
            return False

    async def async_fetch_islamic_calendar(self, year: int) -> bool:
        """Fetch and cache the daily Islamic Calendar JSON from ashcoding/sg-muis-prayer-data."""
        url = GITHUB_ISLAMIC_CALENDAR_URL_TEMPLATE.format(year=year)
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=15) as res:
                    if res.status != 200:
                        _LOGGER.debug(
                            "Islamic Calendar for %s not available yet (status %s)",
                            year,
                            res.status,
                        )
                        return False
                    payload = await res.json(content_type=None)
                    days = payload.get("days", []) if isinstance(payload, dict) else []
                    if not days:
                        return False

                    await self._get_islamic_calendar_store(year).async_save({
                        "days": days,
                        "last_sync": _now_sgt().isoformat(),
                    })
                    current_year = _now_sgt().year
                    if year == current_year:
                        self.islamic_calendar = days
                        self.islamic_calendar_year = year
                    elif year == current_year + 1:
                        self.next_year_islamic_calendar = days
                        self.next_year_islamic_calendar_year = year
                    _LOGGER.info("Fetched and cached %s Islamic calendar days for %s", len(days), year)
                    return True
        except Exception as err:
            _LOGGER.warning("Error fetching Islamic Calendar for %s: %s", year, err)
            return False

    async def async_fetch_islamic_dates(self, year: int) -> bool:
        """Fetch and cache Key Islamic Dates JSON from ashcoding/sg-muis-prayer-data."""
        url = GITHUB_ISLAMIC_DATES_URL_TEMPLATE.format(year=year)
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=15) as res:
                    if res.status != 200:
                        _LOGGER.debug(
                            "Key Islamic Dates for %s not available yet (status %s)",
                            year,
                            res.status,
                        )
                        return False
                    payload = await res.json(content_type=None)
                    events = payload.get("events", []) if isinstance(payload, dict) else []
                    if not events:
                        return False

                    await self._get_islamic_dates_store(year).async_save({
                        "events": events,
                        "last_sync": _now_sgt().isoformat(),
                    })
                    current_year = _now_sgt().year
                    if year == current_year:
                        self.islamic_dates = events
                        self.islamic_dates_year = year
                    elif year == current_year + 1:
                        self.next_year_islamic_dates = events
                        self.next_year_islamic_dates_year = year
                    _LOGGER.info("Fetched and cached %s Key Islamic Dates for %s", len(events), year)
                    return True
        except Exception as err:
            _LOGGER.warning("Error fetching Key Islamic Dates for %s: %s", year, err)
            return False

    def _promote_next_year_if_ready(self, current_year: int) -> bool:
        """Promote preloaded next-year datasets when the calendar year rolls over (UTC+8)."""
        promoted = False
        if (
            self.data_year != current_year
            and self.next_year_data
            and self.next_year_data_year == current_year
        ):
            _LOGGER.info("Promoting preloaded prayer schedule for %s", current_year)
            self.data = self.next_year_data
            self.data_year = current_year
            if self.next_year_last_sync:
                self.last_sync_success = self.next_year_last_sync
            if self.next_year_data_source:
                self.data_source = self.next_year_data_source
            self.next_year_data = []
            self.next_year_data_year = None
            self.next_year_last_sync = None
            self.next_year_data_source = None
            self.sync_status = "success"
            promoted = True

        if (
            self.islamic_calendar_year != current_year
            and self.next_year_islamic_calendar
            and self.next_year_islamic_calendar_year == current_year
        ):
            self.islamic_calendar = self.next_year_islamic_calendar
            self.islamic_calendar_year = current_year
            self.next_year_islamic_calendar = []
            self.next_year_islamic_calendar_year = None

        if (
            self.islamic_dates_year != current_year
            and self.next_year_islamic_dates
            and self.next_year_islamic_dates_year == current_year
        ):
            self.islamic_dates = self.next_year_islamic_dates
            self.islamic_dates_year = current_year
            self.next_year_islamic_dates = []
            self.next_year_islamic_dates_year = None

        return promoted

    async def async_periodic_check(self, now_time):
        """Run periodic check for current year data and Nov/Dec next-year prefetch (UTC+8)."""
        today = _now_sgt().date()
        current_year = today.year

        # 1. Reload or promote current year's data if missing or stale from a previous year
        if not self.data or self.data_year != current_year:
            if not self._promote_next_year_if_ready(current_year):
                if self.data_year is not None and self.data_year != current_year:
                    _LOGGER.info(
                        "Year rolled over from %s to %s; reloading current year's schedule...",
                        self.data_year,
                        current_year,
                    )
                    self.data = []
                    self.data_year = None
                else:
                    _LOGGER.info("Current year schedule data is missing. Reloading...")
                await self.async_load_current_year_data()

        # Ensure current year Islamic calendar & Key Islamic dates are loaded if missing
        if not self.islamic_calendar or self.islamic_calendar_year != current_year:
            self._promote_next_year_if_ready(current_year)
            if not self.islamic_calendar or self.islamic_calendar_year != current_year:
                await self.async_fetch_islamic_calendar(current_year)
        if not self.islamic_dates or self.islamic_dates_year != current_year:
            self._promote_next_year_if_ready(current_year)
            if not self.islamic_dates or self.islamic_dates_year != current_year:
                await self.async_fetch_islamic_dates(current_year)

        # 2. Fetch next year's data in November/December if missing (once a week)
        if today.month in (11, 12):
            next_year = current_year + 1
            next_year_cache = await self._get_store(next_year).async_load()
            missing_prayer = not next_year_cache and not self.next_year_data
            missing_cal = not self.next_year_islamic_calendar
            missing_dates = not self.next_year_islamic_dates

            if missing_prayer or missing_cal or missing_dates:
                now = _now_sgt()
                if (
                    self._last_next_year_check is None
                    or now - self._last_next_year_check > timedelta(days=7)
                ):
                    self._last_next_year_check = now
                    if missing_prayer:
                        _LOGGER.info(
                            "It is %s; checking for next year's (%s) prayer schedule...",
                            today.strftime("%B"),
                            next_year,
                        )
                        success = await self.async_fetch_individual_year(next_year)
                        if not success:
                            _LOGGER.warning(
                                "Could not find next year's (%s) schedule yet. Will retry in a week.",
                                next_year,
                            )
                    if missing_cal:
                        await self.async_fetch_islamic_calendar(next_year)
                    if missing_dates:
                        await self.async_fetch_islamic_dates(next_year)

    def get_schedule_for_date(self, date_str: str):
        """Get the prayer schedule record for a specific date (YYYY-MM-DD, UTC+8)."""
        year = int(date_str.split("-")[0])
        current_year = _now_sgt().year

        if year == current_year:
            self._promote_next_year_if_ready(current_year)
            records = self.data if self.data_year == current_year else []
        elif year == current_year + 1:
            records = self.next_year_data if self.next_year_data_year == year else []
        else:
            records = []

        for rec in records:
            if rec.get("Date") == date_str:
                return rec
        return None

    def get_islamic_calendar_for_date(self, date_str: str) -> dict | None:
        """Get the daily Hijri calendar entry for a specific Gregorian date (YYYY-MM-DD, UTC+8)."""
        year = int(date_str.split("-")[0])
        current_year = _now_sgt().year

        if year == current_year:
            self._promote_next_year_if_ready(current_year)
            days = self.islamic_calendar if self.islamic_calendar_year == current_year else []
        elif year == current_year + 1:
            days = (
                self.next_year_islamic_calendar
                if self.next_year_islamic_calendar_year == year
                else []
            )
        else:
            days = []

        for item in days:
            if item.get("date") == date_str:
                return item
        return None

    def get_next_islamic_event(self, today_str: str) -> dict | None:
        """Return today's or the next upcoming Key Islamic Event on or after `today_str`."""
        current_year = _now_sgt().year
        self._promote_next_year_if_ready(current_year)

        combined: list[dict] = []
        if self.islamic_dates_year == current_year:
            combined.extend(self.islamic_dates)
        if self.next_year_islamic_dates_year == current_year + 1:
            combined.extend(self.next_year_islamic_dates)

        upcoming = [ev for ev in combined if ev.get("date", "") >= today_str]
        if not upcoming:
            return None
        upcoming.sort(key=lambda ev: ev["date"])
        return upcoming[0]
