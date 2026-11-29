import os
import logging
import datetime
from datetime import timedelta
import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.storage import Store
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from .const import DOMAIN, CONF_COLLECTION_ID

_LOGGER = logging.getLogger(__name__)

EXPECTED_RECORD_KEYS = {"Date", "Subuh", "Syuruk", "Zohor", "Asar", "Maghrib", "Isyak"}
ISSUE_UPSTREAM_SCHEMA = "upstream_schema_changed"
ISSUE_LEARN_MORE_URL = "https://github.com/ashcoding/sg-muslim-prayer-timetable-from-muis/issues"

class MuslimPrayerCoordinator:
    """Class to manage fetching and caching SG Muslim Prayer Timetable from MUIS."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry):
        self.hass = hass
        self.entry = entry
        self.collection_id = entry.data.get(CONF_COLLECTION_ID)
        
        self.data = []  # Current year's data records
        self.data_year: int | None = None
        self.next_year_data = []  # Preloaded next year's data (used in Dec)
        self.next_year_data_year: int | None = None
        self.last_sync_success = None
        self.sync_status = "initial"
        self.schema_error: str | None = None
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
        if year == dt_util.now().year and self.sync_status != "schema_changed":
            self.sync_status = "failed"

    def _validate_records(self, records: list[dict]) -> str | None:
        """Return an error reason if downloaded records do not match expected MUIS schema."""
        sample = records[0]
        if not isinstance(sample, dict):
            return "Datastore record is not a JSON object"
        missing = sorted(EXPECTED_RECORD_KEYS - set(sample.keys()))
        if missing:
            return f"Missing expected fields: {', '.join(missing)}"
        date_val = sample.get("Date")
        if not isinstance(date_val, str) or len(date_val.split("-")) != 3:
            return f"Unexpected Date format: {date_val!r}"
        return None

    def _report_schema_issue(self, year: int, reason: str) -> None:
        """Surface an upstream format change in Home Assistant Repairs and status sensor."""
        _LOGGER.error("Upstream data.gov.sg schema change detected for %s: %s", year, reason)
        self.sync_status = "schema_changed"
        self.schema_error = reason
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            ISSUE_UPSTREAM_SCHEMA,
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key=ISSUE_UPSTREAM_SCHEMA,
            translation_placeholders={"year": str(year), "reason": reason},
            learn_more_url=ISSUE_LEARN_MORE_URL,
        )

    def _clear_schema_issue(self) -> None:
        """Clear any previously reported upstream schema issue after a valid fetch."""
        if self.schema_error is not None:
            self.schema_error = None
        ir.async_delete_issue(self.hass, DOMAIN, ISSUE_UPSTREAM_SCHEMA)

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

    async def async_fetch_individual_year(self, year: int) -> bool:
        """Scan the Collection to locate and cache a specific year's dataset."""
        collection_url = f"https://api-production.data.gov.sg/v2/public/api/collections/{self.collection_id}/metadata"
        _LOGGER.info("Scanning collection %s for year %s schedule...", self.collection_id, year)
        
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(collection_url, timeout=15) as response:
                    if response.status != 200:
                        _LOGGER.error("Failed to fetch collection metadata, status: %s", response.status)
                        self._set_fetch_failed(year)
                        return False
                    
                    payload = await response.json()
                    collection_meta = payload.get("data", {}).get("collectionMetadata")
                    if not isinstance(collection_meta, dict) or not isinstance(
                        collection_meta.get("childDatasets"), list
                    ):
                        self._report_schema_issue(
                            year, "Unexpected collectionMetadata structure from data.gov.sg"
                        )
                        return False
                    child_datasets = collection_meta["childDatasets"]
                    
                    # 1. Loop through child datasets to find the target year
                    target_resource_id = None
                    for ds_id in child_datasets:
                        ds_meta_url = f"https://api-production.data.gov.sg/v2/public/api/datasets/{ds_id}/metadata"
                        async with session.get(ds_meta_url, timeout=10) as meta_res:
                            if meta_res.status != 200:
                                continue
                            meta_payload = await meta_res.json()
                            ds_name = meta_payload.get("data", {}).get("name", "")
                            
                            # Skip consolidated dataset
                            if "consolidated" in ds_name.lower():
                                continue
                            
                            # Check if the year matches the title
                            if str(year) in ds_name:
                                _LOGGER.info("Found matching dataset for %s: %s (%s)", year, ds_name, ds_id)
                                target_resource_id = ds_id
                                break
                    
                    if not target_resource_id:
                        _LOGGER.warning("Could not find dataset for year %s in collection %s", year, self.collection_id)
                        self._set_fetch_failed(year)
                        return False
                    
                    # 2. Download matching year's datastore records
                    datastore_url = f"https://data.gov.sg/api/action/datastore_search?resource_id={target_resource_id}&limit=400"
                    async with session.get(datastore_url, timeout=15) as ds_res:
                        if ds_res.status != 200:
                            _LOGGER.error("Failed to download datastore for resource %s", target_resource_id)
                            self._set_fetch_failed(year)
                            return False
                        
                        ds_payload = await ds_res.json()
                        if not ds_payload.get("success"):
                            _LOGGER.error("Datastore search returned unsuccessful: %s", ds_payload)
                            self._set_fetch_failed(year)
                            return False
                        
                        records = ds_payload.get("result", {}).get("records", [])
                        if not records:
                            _LOGGER.error("No records found in datastore response")
                            self._set_fetch_failed(year)
                            return False

                        schema_err = self._validate_records(records)
                        if schema_err:
                            self._report_schema_issue(year, schema_err)
                            return False

                        self._clear_schema_issue()
                        
                        # 3. Cache the records locally
                        now_str = dt_util.now().isoformat()
                        year_store = self._get_store(year)
                        await year_store.async_save({
                            "records": records,
                            "last_sync": now_str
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
                            
                        _LOGGER.info("Successfully fetched and cached %s records for year %s", len(records), year)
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
