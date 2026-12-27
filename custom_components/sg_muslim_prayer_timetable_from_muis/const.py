DOMAIN = "sg_muslim_prayer_timetable_from_muis"
NAME = "SG Muslim Prayer Timetable from MUIS"

DEFAULT_COLLECTION_ID = "2312"
CONF_COLLECTION_ID = "collection_id"
CONF_CUSTOM_DATASET_ID = "custom_dataset_id"

# Fallback standalone dataset IDs published outside Collection 2312 on data.gov.sg
KNOWN_YEAR_DATASETS: dict[int, str] = {
    2027: "d_834d4037a006fcf90d5793012bf67ba9",
}
