import datetime
import logging
import re
from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN, SGT, TIMEZONE_LABEL

_LOGGER = logging.getLogger(__name__)


def _now_sgt() -> datetime.datetime:
    """Return current datetime in Singapore Time (UTC+8)."""
    now = dt_util.now()
    return now.astimezone(SGT) if now.tzinfo is not None else now.replace(tzinfo=SGT)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the SG Muslim Prayer Timetable from MUIS sensors."""
    coordinator = hass.data[DOMAIN][entry.entry_id]

    prayers = ["Subuh", "Syuruk", "Zohor", "Asar", "Maghrib", "Isyak"]
    entities: list[SensorEntity] = [
        MuslimPrayerSensor(coordinator, prayer)
        for prayer in prayers
    ]
    entities.append(MuslimPrayerHijriDateSensor(coordinator))
    entities.append(MuslimPrayerNextEventSensor(coordinator))
    entities.append(MuslimPrayerStatusSensor(coordinator))

    async_add_entities(entities, update_before_add=True)


class MuslimPrayerSensor(SensorEntity):
    """Representation of a Singapore MUIS Muslim Prayer Time sensor (UTC+8)."""

    def __init__(self, coordinator, prayer_name):
        self.coordinator = coordinator
        self.prayer_name = prayer_name
        self._attr_name = f"{prayer_name} Prayer"
        self._attr_unique_id = f"{coordinator.entry.entry_id}_{prayer_name.lower()}_prayer"
        self._attr_device_class = "timestamp"
        self.entity_id = f"sensor.sg_muis_{prayer_name.lower()}_prayer"

    def _parse_prayer_datetime(
        self, target_date: datetime.date, time_str: str
    ) -> datetime.datetime:
        """Parse HH:MM (or space-separated H MM) into a Singapore UTC+8 datetime."""
        hour, minute = map(int, re.split(r"[:\s]+", time_str.strip()))
        if self.prayer_name in ("Zohor", "Asar", "Maghrib", "Isyak") and hour < 12:
            if self.prayer_name != "Zohor" or hour < 11:
                hour += 12
        return datetime.datetime(
            target_date.year, target_date.month, target_date.day, hour, minute, 0, tzinfo=SGT
        )

    @property
    def native_value(self):
        """Return the next upcoming Singapore (UTC+8) timestamp for this prayer."""
        now = _now_sgt()
        today_date = now.date()
        tomorrow_date = today_date + datetime.timedelta(days=1)

        today_sched = self.coordinator.get_schedule_for_date(today_date.isoformat())
        if today_sched:
            time_str = today_sched.get(self.prayer_name)
            if time_str:
                prayer_time_today = self._parse_prayer_datetime(today_date, time_str)
                if now < prayer_time_today:
                    return prayer_time_today

        tomorrow_sched = self.coordinator.get_schedule_for_date(tomorrow_date.isoformat())
        if tomorrow_sched:
            time_str_tomorrow = tomorrow_sched.get(self.prayer_name)
            if time_str_tomorrow:
                return self._parse_prayer_datetime(tomorrow_date, time_str_tomorrow)

        return None

    @property
    def extra_state_attributes(self):
        """Return timezone metadata."""
        return {"timezone": TIMEZONE_LABEL}


class MuslimPrayerHijriDateSensor(SensorEntity):
    """Sensor exposing today's official MUIS Hijri date in Singapore (UTC+8)."""

    def __init__(self, coordinator):
        self.coordinator = coordinator
        self._attr_name = "MUIS Hijri Date"
        self._attr_unique_id = f"{coordinator.entry.entry_id}_hijri_date"
        self._attr_icon = "mdi:calendar-month"
        self.entity_id = "sensor.sg_muis_hijri_date"

    def _today_entry(self) -> dict | None:
        return self.coordinator.get_islamic_calendar_for_date(_now_sgt().date().isoformat())

    @property
    def native_value(self):
        """Return today's Hijri date string (e.g. '23 Rejab 1448H')."""
        entry = self._today_entry()
        return entry.get("hijri_date") if entry else None

    @property
    def extra_state_attributes(self):
        """Return structured Hijri date fields and any special date for today."""
        entry = self._today_entry()
        if not entry:
            return {"timezone": TIMEZONE_LABEL}
        return {
            "gregorian_date": entry.get("date"),
            "day": entry.get("day"),
            "hijri_day": entry.get("hijri_day"),
            "hijri_month": entry.get("hijri_month"),
            "hijri_year": entry.get("hijri_year"),
            "special_date": entry.get("special_date"),
            "timezone": TIMEZONE_LABEL,
        }


class MuslimPrayerNextEventSensor(SensorEntity):
    """Sensor exposing today's or the next upcoming MUIS Key Islamic Event (UTC+8)."""

    def __init__(self, coordinator):
        self.coordinator = coordinator
        self._attr_name = "MUIS Next Islamic Event"
        self._attr_unique_id = f"{coordinator.entry.entry_id}_next_islamic_event"
        self._attr_icon = "mdi:star-crescent"
        self.entity_id = "sensor.sg_muis_next_islamic_event"

    def _next_event(self) -> dict | None:
        return self.coordinator.get_next_islamic_event(_now_sgt().date().isoformat())

    @property
    def native_value(self):
        """Return the name of the next upcoming Key Islamic Event."""
        ev = self._next_event()
        return ev.get("event") if ev else None

    @property
    def extra_state_attributes(self):
        """Return event date, Hijri date, days until event, and full yearly list."""
        today = _now_sgt().date()
        ev = self._next_event()
        if not ev:
            return {"timezone": TIMEZONE_LABEL}
        ev_date = datetime.date.fromisoformat(ev["date"])
        days_until = (ev_date - today).days
        return {
            "date": ev.get("date"),
            "gregorian_date": ev.get("gregorian_date"),
            "day": ev.get("day"),
            "hijri_date": ev.get("hijri_date"),
            "days_until": days_until,
            "is_today": days_until == 0,
            "events": self.coordinator.islamic_dates,
            "timezone": TIMEZONE_LABEL,
        }


class MuslimPrayerStatusSensor(SensorEntity):
    """Sensor to report the sync and data status of Muslim Prayer Timetables."""

    def __init__(self, coordinator):
        self.coordinator = coordinator
        self._attr_name = "Muslim Prayers Last Sync"
        self._attr_unique_id = f"{coordinator.entry.entry_id}_last_sync"
        self.entity_id = "sensor.sg_muis_last_sync"

    @property
    def native_value(self):
        """Return the sync status."""
        today = _now_sgt().date()
        if not self.coordinator.data:
            return "missing_schedule_data"

        if today.month in (11, 12):
            if not self.coordinator.next_year_data:
                return "awaiting_next_year_schedule"

        return self.coordinator.sync_status

    @property
    def extra_state_attributes(self):
        """Return diagnostic state attributes."""
        return {
            "last_sync_success": self.coordinator.last_sync_success,
            "collection_id": self.coordinator.collection_id,
            "data_source": self.coordinator.data_source,
            "has_current_year_data": len(self.coordinator.data) > 0,
            "has_next_year_data": len(self.coordinator.next_year_data) > 0,
            "current_year_records_count": len(self.coordinator.data),
            "next_year_records_count": len(self.coordinator.next_year_data),
            "has_islamic_calendar": len(self.coordinator.islamic_calendar) > 0,
            "has_islamic_dates": len(self.coordinator.islamic_dates) > 0,
            "timezone": TIMEZONE_LABEL,
        }
