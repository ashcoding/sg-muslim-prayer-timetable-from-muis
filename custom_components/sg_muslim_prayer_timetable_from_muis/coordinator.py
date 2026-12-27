import os
import logging
import datetime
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
)

_LOGGER = logging.getLogger(__name__)

class MuslimPrayerCoordinator:
    """Class to manage fetching and caching SG Muslim Prayer Timetable from MUIS."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry):
        self.hass = hass
        self.entry = entry
        self.collection_id = entry.data.get(CONF_COLLECTION_ID)
        options = getattr(entry, "options", None) or {}
        self.custom_dataset_id = (options.get(CONF_CUSTOM_DATASET_ID) or "").strip() or None
        
        self.data = []  # Current year's data records
        self.data_year: int | None = None
        self.next_year_data = []  # Preloaded next year's data (used in Dec)
        self.next_year_data_year: int | None = None
        self.last_sync_success = None
        self.sync_status = "initial"
        self._periodic_listener = None
        self._last_next_year_check = None

    async def async_setup(self):
        """Set up the coordinator."""
        # 1. Load current year's cached data or fetch if missing
        await self.async_load_current_year_data()

        # 2. Register periodic listener to check/retry fetching data (every 2 hours)
        self._periodic_listener = async_track_time_interval(
            self.hass, self.async_periodic_check, timedelta(hours=2)
        )
        self.entry.async_on_unload(self._periodic_listener)
        
        # Trigger an immediate check at startup
        await self.async_periodic_check(dt_util.now())

    def _get_store(self, year: int) -> Store:
        """Get the storage helper for a specific year."""
        return Store(self.hass, 1, f"muslim_prayers_{year}")

    def _set_fetch_failed(self, year: int) -> None:
        """Only mark sync_status as failed when fetching the current year fails."""
        if year == dt_util.now().year:
            self.sync_status = "failed"

    async def async_load_current_year_data(self):
        """Load current year's data from cache, or fetch it if missing."""
        today = dt_util.now().date()
        current_year = today.year
        
        # Load current year cache
        store = self._get_store(current_year)
        cached_data = await store.async_load()
        if cached_data:
            _LOGGER.info("Loaded cached Muslim Prayer times for %s", current_year)
            self.data = cached_data.get("records", [])
            self.data_year = current_year
            self.last_sync_success = cached_data.get("last_sync")
            self.sync_status = "success"
        else:
            _LOGGER.warning("No cache found for %s. Fetching from API...", current_year)
            await self.async_fetch_individual_year(current_year)

        # Preload next year's cache if we are in December
        if today.month == 12:
            next_year_store = self._get_store(current_year + 1)
            next_year_cache = await next_year_store.async_load()
            if next_year_cache:
                self.next_year_data = next_year_cache.get("records", [])
                self.next_year_data_year = current_year + 1
                _LOGGER.info("Preloaded next year's cached prayer times for %s", current_year + 1)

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

    async def async_fetch_individual_year(self, year: int) -> bool:
        """Locate and cache a specific year's dataset from data.gov.sg."""
        try:
            async with aiohttp.ClientSession() as session:
                target_resource_id = await self._resolve_dataset_id(session, year)
                if not target_resource_id:
                    _LOGGER.warning(
                        "Could not find dataset for year %s in collection %s or fallbacks",
                        year,
                        self.collection_id,
                    )
                    self._set_fetch_failed(year)
                    return False

                # Download matching year's datastore records
                datastore_url = f"https://data.gov.sg/api/action/datastore_search?resource_id={target_resource_id}&limit=400"
                async with session.get(datastore_url, timeout=15) as ds_res:
                    if ds_res.status != 200:
                        _LOGGER.error(
                            "Failed to download datastore for resource %s",
                            target_resource_id,
                        )
                        self._set_fetch_failed(year)
                        return False

                    ds_payload = await ds_res.json()
                    if not ds_payload.get("success"):
                        _LOGGER.error(
                            "Datastore search returned unsuccessful: %s", ds_payload
                        )
                        self._set_fetch_failed(year)
                        return False

                    records = ds_payload.get("result", {}).get("records", [])
                    if not records:
                        _LOGGER.error("No records found in datastore response")
                        self._set_fetch_failed(year)
                        return False

                    # Cache the records locally
                    now_str = dt_util.now().isoformat()
                    year_store = self._get_store(year)
                    await year_store.async_save({
                        "records": records,
                        "last_sync": now_str,
                    })

                    # Update current state if it matches active year
                    current_year = dt_util.now().year
                    if year == current_year:
                        self.data = records
                        self.data_year = year
                        self.last_sync_success = now_str
                        self.sync_status = "success"
                    elif year == current_year + 1:
                        self.next_year_data = records
                        self.next_year_data_year = year

                    _LOGGER.info(
                        "Successfully fetched and cached %s records for year %s",
                        len(records),
                        year,
                    )
                    return True
                        
        except Exception as err:
            _LOGGER.error("Error fetching and caching individual year %s: %s", year, err)
            self._set_fetch_failed(year)
            return False

    def _promote_next_year_if_ready(self, current_year: int) -> bool:
        """Promote preloaded next-year data when the calendar year rolls over."""
        if (
            self.data_year != current_year
            and self.next_year_data
            and self.next_year_data_year == current_year
        ):
            _LOGGER.info("Promoting preloaded schedule for %s", current_year)
            self.data = self.next_year_data
            self.data_year = current_year
            self.next_year_data = []
            self.next_year_data_year = None
            self.sync_status = "success"
            return True
        return False

    async def async_periodic_check(self, now_time):
        """Run periodic check to fetch current year data (if missing) and next year data (if in Nov/Dec and missing)."""
        today = dt_util.now().date()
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
            
        # 2. Fetch next year's data in November/December if missing (once a week)
        if today.month in [11, 12]:
            next_year = current_year + 1
            next_year_store = self._get_store(next_year)
            next_year_cache = await next_year_store.async_load()
            
            if not next_year_cache and not self.next_year_data:
                now = dt_util.now()
                if (
                    self._last_next_year_check is None
                    or now - self._last_next_year_check > timedelta(days=7)
                ):
                    self._last_next_year_check = now
                    _LOGGER.info("It is %s but next year's schedule cache (%s) is missing. Checking API...", today.strftime("%B"), next_year)
                    success = await self.async_fetch_individual_year(next_year)
                    if success:
                        _LOGGER.info("Successfully fetched and cached next year's (%s) schedule!", next_year)
                    else:
                        _LOGGER.warning("Could not find next year's (%s) schedule on data.gov.sg yet. Will retry in a week.", next_year)

    def get_schedule_for_date(self, date_str: str):
        """Get the prayer schedule record for a specific date (YYYY-MM-DD)."""
        year = int(date_str.split("-")[0])
        current_year = dt_util.now().year
        
        # Pick the active dataset array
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
