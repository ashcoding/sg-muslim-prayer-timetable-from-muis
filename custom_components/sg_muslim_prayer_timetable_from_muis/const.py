from datetime import timedelta, timezone

DOMAIN = "sg_muslim_prayer_timetable_from_muis"
NAME = "SG Muslim Prayer Timetable from MUIS"

DEFAULT_COLLECTION_ID = "2312"
CONF_COLLECTION_ID = "collection_id"
CONF_CUSTOM_DATASET_ID = "custom_dataset_id"

# All MUIS prayer timetables and Islamic dates are strictly in Singapore Time (UTC+8)
SGT = timezone(timedelta(hours=8))
TIMEZONE_LABEL = "Asia/Singapore (UTC+8)"

# Fallback standalone dataset IDs published outside Collection 2312 on data.gov.sg
KNOWN_YEAR_DATASETS: dict[int, str] = {
    2027: "d_834d4037a006fcf90d5793012bf67ba9",
}

# Verified companion GitHub data mirror (used as fallback for prayer times & primary for Islamic dates)
GITHUB_DATA_BASE_URL = "https://raw.githubusercontent.com/ashcoding/sg-muis-prayer-data/main"
GITHUB_PRAYER_URL_TEMPLATE = (
    f"{GITHUB_DATA_BASE_URL}/Year/{{year}}/SG-MUIS-Prayer-Time-{{year}}.json"
)
GITHUB_ISLAMIC_CALENDAR_URL_TEMPLATE = (
    f"{GITHUB_DATA_BASE_URL}/Islamic-Calendar/{{year}}/SG-MUIS-Islamic-Calendar-{{year}}.json"
)
GITHUB_ISLAMIC_DATES_URL_TEMPLATE = (
    f"{GITHUB_DATA_BASE_URL}/Islamic-Dates/{{year}}/SG-MUIS-Islamic-Dates-{{year}}.json"
)
