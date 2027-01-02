<div align="center">

# Bismillahirrahmanirrahim
*In the name of Allah, the Most Gracious, the Most Merciful*

[![Python tests](https://github.com/ashcoding/sg-muslim-prayer-timetable-from-muis/actions/workflows/test.yml/badge.svg)](https://github.com/ashcoding/sg-muslim-prayer-timetable-from-muis/actions/workflows/test.yml)

---
</div>

# 🕋 SG Muslim Prayer Timetable from MUIS (Home Assistant Custom Integration)

This directory contains **SG Muslim Prayer Timetable from MUIS**: a native Home Assistant custom integration that automates the tracking of accurate local prayer times, daily Hijri dates, and Key Islamic Events in **Singapore** using official open data from MUIS via https://data.gov.sg/ and the verified companion archive [`ashcoding/sg-muis-prayer-data`](https://github.com/ashcoding/sg-muis-prayer-data).

> **Singapore Only (`UTC+8`):** All prayer times, Hijri calendar dates, and Key Islamic Dates are published by **MUIS (Majlis Ugama Islam Singapura)** for **Singapore** and are strictly anchored to **Singapore Time (`Asia/Singapore`, `UTC+8`)**.

---

## ✨ Features

- **Yearly Offline Caching:** Downloads prayer times once from `data.gov.sg` and saves them locally grouped by year (`muslim_prayers_{year}` in HA `.storage`).
- **Automatic GitHub Fallback (2027, 2028+):** Uses `data.gov.sg` (Collection `2312` → Custom Dataset ID → standalone dataset `d_834d4037a006fcf90d5793012bf67ba9` for 2027) as primary, and automatically falls back to [`ashcoding/sg-muis-prayer-data`](https://github.com/ashcoding/sg-muis-prayer-data) (`Year/{year}/SG-MUIS-Prayer-Time-{year}.json`) if `data.gov.sg` is unavailable or hasn't published the year yet.
- **Daily Hijri Date & Key Islamic Dates:** Automatically fetches and caches MUIS's official daily Gregorian ↔ Hijri calendar (`Islamic-Calendar/{year}`) and Key Islamic Events (`Islamic-Dates/{year}`) from `ashcoding/sg-muis-prayer-data` — exposing `sensor.sg_muis_hijri_date` and `sensor.sg_muis_next_islamic_event`.
- **Config Flow & Options UI:** Fully configurable via Settings -> Devices & Services. Users can input a custom Collection ID (Default: `2312`) and optionally configure a standalone Dataset ID (e.g. `d_...`) via **Configure** if a future year is published outside Collection `2312`.
- **Periodic Checks & Retry Logic:**
  - The coordinator runs a periodic background check every 2 hours to ensure the current year's data is loaded.
  - If a download attempt failed (e.g. internet down at startup or setup), it automatically retries every 2 hours until the data is successfully fetched and cached.
  - During November and December, it checks at most once a week for next year's schedule and Islamic dates. Once cached locally, network requests stop.
- **Graceful Rollover & Failure:** Automatically promotes preloaded next-year datasets at Singapore midnight (`00:00 UTC+8`) on January 1 without needing a restart. If a new year arrives and data is still unavailable, entities quietly report `unavailable` with a diagnostic state on `sensor.sg_muis_last_sync`.

---

## 📂 Installation

1. Copy the `custom_components/sg_muslim_prayer_timetable_from_muis` folder to your Home Assistant's `/config/custom_components/` directory.
2. Restart Home Assistant.
3. Go to **Settings > Devices & Services > Add Integration**.
4. Search for **"SG Muslim Prayer Timetable from MUIS"** and click add.
5. (Optional) Provide a custom **Collection ID**, or leave it as default (`2312`) to use the Singapore Muslim Prayer Timetables collection on `data.gov.sg`.

---

## 📡 Exposed Entities

All timestamps and dates are in **Singapore Time (`Asia/Singapore`, `UTC+8`)**:

- `sensor.sg_muis_subuh_prayer` (Timestamp: Next Subuh)
- `sensor.sg_muis_syuruk_prayer` (Timestamp: Next Syuruk)
- `sensor.sg_muis_zohor_prayer` (Timestamp: Next Zohor)
- `sensor.sg_muis_asar_prayer` (Timestamp: Next Asar)
- `sensor.sg_muis_maghrib_prayer` (Timestamp: Next Maghrib)
- `sensor.sg_muis_isyak_prayer` (Timestamp: Next Isyak)
- `sensor.sg_muis_hijri_date` (Today's official MUIS Hijri date, e.g. `23 Rejab 1448H`; attributes: `hijri_day`, `hijri_month`, `hijri_year`, `gregorian_date`, `special_date`, `timezone`)
- `sensor.sg_muis_next_islamic_event` (Today's or next upcoming Key Islamic Event, e.g. `Israk Mikraj`, `Hari Raya Aidilfitri`; attributes: `date`, `gregorian_date`, `day`, `hijri_date`, `days_until`, `is_today`, `events`, `timezone`)
- `sensor.sg_muis_last_sync` (Status sensor: `success`, `missing_schedule_data`, or `awaiting_next_year_schedule`; attributes include `data_source`, `has_islamic_calendar`, `has_islamic_dates`, `timezone`)

---

## 🤖 Example Automations

Because this integration registers all prayer times as native Home Assistant **Timestamp Sensors**, you can easily use them as triggers in your automation rules.

Here are three practical examples using modern YAML syntax:

### 1. Play the Azan audio on a Media Player at Zohor
This automation triggers when the Zohor timestamp is reached and plays a local Azan MP3 file on a smart speaker:

```yaml
alias: "Play Azan at Zohor"
description: "Triggered by the MUIS Zohor sensor to play Azan audio on a media player"
trigger:
  - trigger: time
    at: sensor.sg_muis_zohor_prayer
action:
  - action: media_player.play_media
    target:
      entity_id: media_player.living_room_speaker
    data:
      media_content_id: "http://192.168.1.1:8123/local/audio/azan.mp3" # Replace with your local HA IP and audio URL
      media_content_type: "music"
```

### 2. Turn on lights at Maghrib
This automation triggers at the exact time of Maghrib to turn on light switches:

```yaml
alias: "Turn on Living Room Lights at Maghrib"
description: "Automatically turns on living room lights when Maghrib prayer starts"
trigger:
  - trigger: time
    at: sensor.sg_muis_maghrib_prayer
action:
  - action: light.turn_on
    target:
      entity_id: light.living_room_lights
    data:
      brightness_pct: 80
```

### 3. Combination: Play Azan and Turn on Lights at Subuh
This automation triggers at Subuh, playing the Azan audio on your smart speaker AND turning on the bedroom lights to a soft brightness:

```yaml
alias: "Subuh Wake Up Routine"
description: "Plays Azan and turns on lights at Subuh time"
trigger:
  - trigger: time
    at: sensor.sg_muis_subuh_prayer
action:
  - action: media_player.play_media
    target:
      entity_id: media_player.living_room_speaker
    data:
      media_content_id: "http://192.168.1.1:8123/local/audio/azan.mp3" # Replace with your local HA IP and audio URL
      media_content_type: "music"
  - action: light.turn_on
    target:
      entity_id: light.bedroom_lights
    data:
      brightness_pct: 30
```

### 4. All-in-One Dashboard Card: Hijri Date, Moon Phase, Next Prayer Countdown & Next Islamic Event
This **Markdown card** combines all prayer sensors, `sensor.sg_muis_hijri_date`, and `sensor.sg_muis_next_islamic_event` into a single compact dashboard widget using only built-in Home Assistant features (no extra frontend plugins required):

```yaml
type: markdown
content: >
  {%- set prayers = [
    states.sensor.sg_muis_subuh_prayer,
    states.sensor.sg_muis_zohor_prayer,
    states.sensor.sg_muis_asar_prayer,
    states.sensor.sg_muis_maghrib_prayer,
    states.sensor.sg_muis_isyak_prayer
  ] -%}
  {%- set valid_prayers = prayers
    | selectattr('state', 'ne', 'unavailable')
    | selectattr('state', 'ne', 'unknown')
    | list -%}
  {%- set next_prayer = (valid_prayers | sort(attribute='state') | first)
    if (valid_prayers | length > 0)
    else states.sensor.sg_muis_subuh_prayer -%}
  {%- set hijri_str = states('sensor.sg_muis_hijri_date') -%}
  {%- set hijri_day = state_attr('sensor.sg_muis_hijri_date', 'hijri_day') | int(1) -%}
  {%- set special_today = state_attr('sensor.sg_muis_hijri_date', 'special_date') -%}
  {%- if hijri_day <= 7 -%}{%- set moon_icon = "mdi:moon-waxing-crescent" -%}
  {%- elif hijri_day <= 12 -%}{%- set moon_icon = "mdi:moon-waxing-gibbous" -%}
  {%- elif hijri_day <= 17 -%}{%- set moon_icon = "mdi:moon-full" -%}
  {%- elif hijri_day <= 22 -%}{%- set moon_icon = "mdi:moon-waning-gibbous" -%}
  {%- else -%}{%- set moon_icon = "mdi:moon-waning-crescent" -%}{%- endif -%}
  {%- if next_prayer.state not in ['unavailable', 'unknown'] -%}
    {%- set diff = as_datetime(next_prayer.state) - now() -%}
    {%- set hrs = (diff.total_seconds() / 3600) | int(0) -%}
    {%- set mins = ((diff.total_seconds() % 3600) / 60) | int(0) -%}
    {%- set prayer_name = next_prayer.name | replace(' Prayer', '') -%}
    {%- set prayer_time = as_timestamp(next_prayer.state) | timestamp_custom('%-I:%M%p') | lower -%}
  {%- else -%}
    {%- set hrs, mins, prayer_name, prayer_time = 0, 0, "Loading...", "--:--" -%}
  {%- endif -%}
  {%- set next_ev = states('sensor.sg_muis_next_islamic_event') -%}
  {%- set ev_days = state_attr('sensor.sg_muis_next_islamic_event', 'days_until') -%}
  {%- set ev_date = state_attr('sensor.sg_muis_next_islamic_event', 'gregorian_date') -%}
  <center>
  <font color="#2196F3" size="5"><ha-icon icon="{{ moon_icon }}" style="width: 24px; height: 24px;"></ha-icon> <b>{{ hijri_str }}</b></font><br>
  <font color="grey" size="3">{{ now().strftime('%A, %d %b %Y') }}</font>
  {%- if special_today -%}<br><font color="#FFB300" size="3"><ha-icon icon="mdi:star-crescent" style="width: 18px; height: 18px;"></ha-icon> <b>{{ special_today }}</b></font>{%- endif -%}
  <br><br>
  <font size="5"><ha-icon icon="mdi:mosque"></ha-icon> <b>Next: {{ prayer_name }}</b></font><br>
  <font size="6">{{ prayer_time }}</font><br>
  <font color="#2196F3" size="3"><b>In {{ '%02d' % hrs }} hrs {{ '%02d' % mins }} mins</b></font>
  {%- if next_ev not in ['unknown', 'unavailable', 'None'] and not special_today -%}<br><br><font color="grey" size="2"><ha-icon icon="mdi:star-crescent" style="width: 16px; height: 16px; color: #FFB300;"></ha-icon> <b>{{ next_ev }}</b> • {{ ev_date }} (in {{ ev_days }} day{{ '' if ev_days == 1 else 's' }})</font>{%- endif -%}
  </center>
```

### 5. Send a Reminder Notification 1 Day Before a Key Islamic Date
Notify your phone at 08:00 SGT the day before any MUIS Key Islamic Date (e.g. Beginning of Fasting, Hari Raya Aidilfitri, Hari Raya Aidiladha):

```yaml
alias: "Remind 1 Day Before Key Islamic Event"
description: "Sends a morning reminder when a MUIS Key Islamic Event is tomorrow"
trigger:
  - trigger: time
    at: "08:00:00"
condition:
  - condition: template
    value_template: "{{ state_attr('sensor.sg_muis_next_islamic_event', 'days_until') == 1 }}"
action:
  - action: notify.notify
    data:
      title: "Tomorrow: {{ states('sensor.sg_muis_next_islamic_event') }}"
      message: "{{ states('sensor.sg_muis_next_islamic_event') }} falls tomorrow ({{ state_attr('sensor.sg_muis_next_islamic_event', 'gregorian_date') }} / {{ state_attr('sensor.sg_muis_next_islamic_event', 'hijri_date') }})."
```

---

## 🛠️ Development & Testing Workflow

If you want to edit and develop the integration locally on your PC and push it to your Home Assistant server:

1. **Deploying Updates:**
   Use Secure Copy (`scp`) to copy changes directly from your development directory to your Home Assistant server:
   ```powershell
   # Copy the entire directory
   scp -r "C:\path\to\your\custom_components\sg_muslim_prayer_timetable_from_muis" root@<YOUR_HA_IP>:/config/custom_components/
   ```
2. **Restarting Home Assistant:**
   Always restart Home Assistant via **Settings > System > Developer Tools > Restart** to reload any changes in python files.

---

## 🗑️ How to Uninstall & Clean Up

To cleanly remove a manual installation of this integration (e.g. before installing it via HACS):

1. **Remove from UI:** Go to **Settings > Devices & Services**, find **SG Muslim Prayer Timetable from MUIS**, click the **3 dots**, and click **Delete**.
2. **Remove Files:** SSH into your Home Assistant server and delete the custom component folder:
   ```bash
   rm -rf /config/custom_components/sg_muslim_prayer_timetable_from_muis
   ```
3. **Clean Cache:** Delete cached JSON timetables from the internal storage to ensure a clean slate:
   ```bash
   rm -f /config/.storage/muslim_prayers_*
   ```
4. **Restart:** Restart Home Assistant.

---

## 🤝 Credits & Acknowledgements

- This integration is only possible due to the public availability of the [Singapore Muslim Prayer Timetables Collection (2312) on data.gov.sg](https://data.gov.sg/collections/2312/view) and the standalone [Muslim Prayer Timetable 2027 dataset on data.gov.sg](https://data.gov.sg/datasets?query=muis&resultId=d_834d4037a006fcf90d5793012bf67ba9).
- Originally vibe coded with **Antigravity 2.91** using **Gemini 3.5 Flash**, with the latest updates built using **Gemini Neon** with directions from **ashcoding**.


