import json
from pathlib import Path

import numpy as np
import pandas as pd

from city_data_pipeline_v0_1.pipeline.cities import (
    CITIES_BY_KEY,
    MAX_LOCATION_DISTANCE_KM,
)

RAW_DIR = Path("./data/raw")

# Folders inside data/raw that hold archived files we do not want to re-process.
IGNORED_RAW_FOLDERS = {"old"}


def read_data():
    # rglob searches the date sub-folders for JSON files
    files = [
        file
        for file in RAW_DIR.rglob("*.json")
        if not IGNORED_RAW_FOLDERS.intersection(file.relative_to(RAW_DIR).parts)
    ]
    # Check if JSON files exist
    if not files:
        raise FileNotFoundError("No JSON files found in raw directory")
    return sorted(files)


def source_file_name(file):
    """Path of a raw file relative to data/raw, e.g. '2026-12-03/riyadh_12-59-41.json'."""
    return file.relative_to(RAW_DIR).as_posix()


def normalize_data(files):
    data_frames = []
    for file in files:
        with open(file, "r", encoding="utf-8") as f:
            data = json.load(f)
        df = pd.json_normalize(data, sep="_")
        # Keep a link back to the raw file (lineage to the raw layer)
        df["source_file"] = source_file_name(file)
        # File names start with the city key we requested, e.g. "hail_20-32-52"
        df["city_key"] = file.stem.split("_")[0]
        data_frames.append(df)
    final_df = pd.concat(
        data_frames,
        axis=0,
        ignore_index=True
    )
    return final_df

 
def clean_data(final_df):
    #rename columns name
    column_mapping = {
        # Location
        "location_name": "city",
        "location_region": "region",
        "location_country": "country",
        "location_lat": "latitude",
        "location_lon": "longitude",
        "location_tz_id": "timezone",
        "location_localtime_epoch": "localtime_epoch",
        "location_localtime": "localtime",

        # Observation Time
        "current_last_updated_epoch": "observation_epoch",
        "current_last_updated": "observed_at",

        # Temperature
        "current_temp_c": "temperature_c",
        "current_temp_f": "temperature_f",
        "current_feelslike_c": "feels_like_c",
        "current_feelslike_f": "feels_like_f",
        "current_windchill_c": "wind_chill_c",
        "current_windchill_f": "wind_chill_f",
        "current_heatindex_c": "heat_index_c",
        "current_heatindex_f": "heat_index_f",
        "current_dewpoint_c": "dew_point_c",
        "current_dewpoint_f": "dew_point_f",
        "current_wetbulb_c": "wet_bulb_c",
        "current_wetbulb_f": "wet_bulb_f",

        # Weather Condition
        "current_is_day": "is_day",
        "current_condition_text": "weather_condition",
        "current_condition_icon": "condition_icon",
        "current_condition_code": "condition_code",

        # Wind
        "current_wind_mph": "wind_speed_mph",
        "current_wind_kph": "wind_speed_kph",
        "current_wind_degree": "wind_direction_degree",
        "current_wind_dir": "wind_direction",
        "current_gust_mph": "wind_gust_mph",
        "current_gust_kph": "wind_gust_kph",

        # Pressure and Precipitation
        "current_pressure_mb": "pressure_mb",
        "current_pressure_in": "pressure_in",
        "current_precip_mm": "precipitation_mm",
        "current_precip_in": "precipitation_in",

        # Other Weather Measurements
        "current_humidity": "humidity",
        "current_cloud": "cloud_cover",
        "current_vis_km": "visibility_km",
        "current_vis_miles": "visibility_miles",
        "current_uv": "uv_index",

        # Rain and Snow
        "current_will_it_rain": "will_rain",
        "current_chance_of_rain": "rain_chance",
        "current_will_it_snow": "will_snow",
        "current_chance_of_snow": "snow_chance",

        # Air Quality
        "current_air_quality_co": "co",
        "current_air_quality_no2": "no2",
        "current_air_quality_o3": "o3",
        "current_air_quality_so2": "so2",
        "current_air_quality_pm2_5": "pm2_5",
        "current_air_quality_pm10": "pm10",
        "current_air_quality_us-epa-index": "us_epa_index",
        "current_air_quality_gb-defra-index": "gb_defra_index",

        # Solar Radiation
        "current_short_rad": "shortwave_radiation",
        "current_diff_rad": "diffuse_radiation",
        "current_dni": "direct_normal_irradiance",
        "current_gti": "global_tilted_irradiance"
    }
    final_df = final_df.rename(columns=column_mapping)

    # Use our own stable city name; the API's name changes ("Hael", "Jizan"...)
    final_df["api_city_name"] = final_df["city"]
    final_df["city"] = final_df["city_key"].map(
        lambda key: CITIES_BY_KEY.get(key, {}).get("name")
    )

    # Convert string columns to datetime
    final_df["localtime"] = pd.to_datetime(final_df["localtime"], errors="coerce")
    final_df["observed_at"] = pd.to_datetime(final_df["observed_at"], errors="coerce")
    return final_df


# Imperial columns are dropped: the pipeline keeps metric units only.
IMPERIAL_COLUMNS = [
    "temperature_f",
    "feels_like_f",
    "wind_chill_f",
    "heat_index_f",
    "dew_point_f",
    "wet_bulb_f",
    "wind_speed_mph",
    "wind_gust_mph",
    "pressure_in",
    "precipitation_in",
    "visibility_miles",
]


def to_utc(local_times, timezones):
    """Convert naive local times to UTC using each row's IANA timezone."""
    result = pd.Series(pd.NaT, index=local_times.index, dtype="datetime64[us, UTC]")
    for tz, idx in timezones.groupby(timezones).groups.items():
        result.loc[idx] = (
            local_times.loc[idx]
            .dt.tz_localize(tz, ambiguous="NaT", nonexistent="NaT")
            .dt.tz_convert("UTC")
        )
    return result


def convert_units(final_df):
    # Wind: km/h -> m/s (1 m/s = 3.6 km/h)
    for kph_col, ms_col in [
        ("wind_speed_kph", "wind_speed_ms"),
        ("wind_gust_kph", "wind_gust_ms"),
    ]:
        if kph_col in final_df.columns:
            final_df[ms_col] = (
                pd.to_numeric(final_df[kph_col], errors="coerce") / 3.6
            ).round(2)

    # Pressure: millibar -> kilopascal (1 kPa = 10 mb)
    if "pressure_mb" in final_df.columns:
        final_df["pressure_kpa"] = (
            pd.to_numeric(final_df["pressure_mb"], errors="coerce") / 10
        ).round(2)

    # Time: API gives local time without a timezone -> store as UTC
    final_df["observed_at_utc"] = to_utc(final_df["observed_at"], final_df["timezone"])

    return final_df.drop(columns=IMPERIAL_COLUMNS, errors="ignore")




def distance_from_requested_city_km(final_df):
    """Great-circle (haversine) distance between the returned and requested city."""
    expected = final_df["city_key"].map(CITIES_BY_KEY)
    exp_lat = expected.map(lambda c: c["lat"] if isinstance(c, dict) else np.nan)
    exp_lon = expected.map(lambda c: c["lon"] if isinstance(c, dict) else np.nan)

    lat1 = np.radians(pd.to_numeric(final_df["latitude"], errors="coerce"))
    lon1 = np.radians(pd.to_numeric(final_df["longitude"], errors="coerce"))
    lat2, lon2 = np.radians(exp_lat.astype(float)), np.radians(exp_lon.astype(float))
    a = (
        np.sin((lat2 - lat1) / 2) ** 2
        + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    )
    return 6371 * 2 * np.arcsin(np.sqrt(a))


def validate_data(final_df):

    # ==================================
    # 0. Check Required Columns
    # ==================================

    required_columns = [
        "city",
        "country",
        "timezone",
        "observed_at",
        "localtime",
        "temperature_c",
        "humidity",
        "wind_speed_kph",
        "wind_gust_kph",
        "pressure_mb",
        "precipitation_mm",
        "latitude",
        "longitude",
        "rain_chance",
        "snow_chance",
        "cloud_cover",
        "wind_direction_degree",
        "visibility_km",
        "uv_index",
        "is_day",
        "will_rain",
        "will_snow"
    ]

    missing_columns = [
        col for col in required_columns
        if col not in final_df.columns
    ]

    if missing_columns:
        raise ValueError(
            f"Missing required columns: {missing_columns}"
        )

    # ==================================
    # 1. Missing Values Validation
    # ==================================

    missing_check = final_df[required_columns].notna().all(axis=1)

    city_check = (
        final_df["city"].notna() &
        final_df["city"].str.strip().ne("")
    )

    # The API sometimes resolves a name to the wrong place
    # (e.g. "Hail" -> Hailar, China), so only Saudi locations are accepted.
    country_check = final_df["country"].eq("Saudi Arabia")

    # The returned location must be close to the city we asked for
    distance_check = (
        distance_from_requested_city_km(final_df) <= MAX_LOCATION_DISTANCE_KM
    )

    # ==================================
    # 2. Numeric Validation
    # ==================================

    numeric_columns = [
        "temperature_c",
        "humidity",
        "wind_speed_kph",
        "wind_gust_kph",
        "pressure_mb",
        "precipitation_mm",
        "latitude",
        "longitude",
        "rain_chance",
        "snow_chance",
        "cloud_cover",
        "wind_direction_degree",
        "visibility_km",
        "uv_index",
        "is_day",
        "will_rain",
        "will_snow"
    ]

    # Optional columns: the API does not always return air quality or
    # solar radiation, so these are only checked when they are present
    optional_numeric_columns = [
        "shortwave_radiation",
        "diffuse_radiation",
        "direct_normal_irradiance",
        "global_tilted_irradiance",
        "pm2_5",
        "pm10",
        "co",
        "no2",
        "o3",
        "so2"
    ]

    for col in numeric_columns + optional_numeric_columns:
        if col in final_df.columns:
            final_df[col] = pd.to_numeric(
                final_df[col],
                errors="coerce"
            )

    numeric_check = (
        final_df[numeric_columns].notna().all(axis=1)
    )

    # ==================================
    # 3. Range Validation
    # ==================================

    humidity_check = final_df["humidity"].between(0, 100)

    rain_check = final_df["rain_chance"].between(0, 100)

    snow_check = final_df["snow_chance"].between(0, 100)

    latitude_check = final_df["latitude"].between(-90, 90)

    longitude_check = final_df["longitude"].between(-180, 180)

    cloud_check = final_df["cloud_cover"].between(0, 100)

    wind_direction_check = (
        final_df["wind_direction_degree"].between(0, 360)
    )

    pressure_check = final_df["pressure_mb"] > 0

    visibility_check = final_df["visibility_km"] >= 0

    # ==================================
    # 4. Non-negative Validation
    # ==================================

    non_negative_columns = [
        "wind_speed_kph",
        "wind_gust_kph",
        "precipitation_mm",
        "uv_index",
        "shortwave_radiation",
        "diffuse_radiation",
        "direct_normal_irradiance",
        "global_tilted_irradiance",
        "pm2_5",
        "pm10",
        "co",
        "no2",
        "o3",
        "so2"
    ]

    non_negative_check = pd.Series(
        True,
        index=final_df.index
    )

    for col in non_negative_columns:

        if col in final_df.columns:

            invalid_values = final_df[col] < 0

            non_negative_check &= ~invalid_values

            print(
                f"Invalid values in column {col}: "
                f"{invalid_values.sum()}"
            )

    # ==================================
    # 5. Datetime Validation
    # ==================================

    datetime_check = (
        final_df["observed_at"].notna() &
        final_df["localtime"].notna() &
        final_df["observed_at_utc"].notna()
    )

    # ==================================
    # 6. Boolean / Binary Validation
    # ==================================

    binary_columns = [
        "is_day",
        "will_rain",
        "will_snow"
    ]

    binary_check = (
        final_df[binary_columns]
        .isin([0, 1])
        .all(axis=1)
    )

    # ==================================
    # 7. Combine All Checks
    # ==================================

    checks = pd.DataFrame(
        {
            "missing_values": missing_check,
            "empty_city": city_check,
            "not_in_saudi_arabia": country_check,
            "location_mismatch": distance_check,
            "non_numeric": numeric_check,
            "humidity_out_of_range": humidity_check,
            "rain_chance_out_of_range": rain_check,
            "snow_chance_out_of_range": snow_check,
            "cloud_cover_out_of_range": cloud_check,
            "latitude_out_of_range": latitude_check,
            "longitude_out_of_range": longitude_check,
            "wind_direction_out_of_range": wind_direction_check,
            "negative_visibility": visibility_check,
            "negative_values": non_negative_check,
            "invalid_pressure": pressure_check,
            "invalid_datetime": datetime_check,
            "invalid_binary_flag": binary_check,
        }
    ).fillna(False)

    valid_mask = checks.all(axis=1)

    # ==================================
    # 8. Separate Valid and Rejected Rows
    # ==================================

    valid_rows = final_df[valid_mask].copy()

    rejected_rows = final_df[~valid_mask].copy()

    # Record why each row was rejected, e.g. "humidity_out_of_range, missing_values"
    rejected_checks = checks[~valid_mask]
    rejected_rows["rejection_reason"] = [
        ", ".join(rejected_checks.columns[~row])
        for row in rejected_checks.to_numpy(dtype=bool)
    ]

    # ==================================
    # 9. Validation Summary
    # ==================================

    print("\n========== DATA QUALITY REPORT ==========")

    print("Total rows:", len(final_df))

    print("Valid rows:", len(valid_rows))

    print("Rejected rows:", len(rejected_rows))

    print(
        "Full duplicates:",
        final_df.duplicated().sum()
    )

    print(
        "City-Time duplicates:",
        final_df.duplicated(
            subset=["city", "observed_at"]
        ).sum()
    )

    print("=========================================")

    # ==================================
    # 10. Save Valid and Rejected Data
    # ==================================

    cleaned_dir = Path("./data/cleaned")

    cleaned_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    valid_path = cleaned_dir / "weather_valid.parquet"

    rejected_path = cleaned_dir / "weather_rejected.parquet"

    valid_rows.to_parquet(
        valid_path,
        index=False
    )

    rejected_rows.to_parquet(
        rejected_path,
        index=False
    )

    print(f"Valid data saved to: {valid_path}")

    print(f"Rejected data saved to: {rejected_path}")

    # ==================================
    # 11. Return Results
    # ==================================

    return valid_rows, rejected_rows

def transform_data():

    files = read_data()

    final_df = normalize_data(files)

    final_df = clean_data(final_df)

    final_df = convert_units(final_df)

    valid_rows, rejected_rows = validate_data(final_df)

    return valid_rows, rejected_rows



if __name__ == "__main__":

    valid_rows, rejected_rows = transform_data()

    print(valid_rows.shape)
    print(rejected_rows.shape)



    # #Read and prepare data
    # files = read_data()
    # final_df = normalize_data(files)
    # final_df = clean_data(final_df)
    # Create a copy for testing
    # test_df = final_df.copy()

    # # 3. Insert an invalid humidity value
    # test_df.loc[test_df.index[0], "humidity"] = 150

    # # 4. Run validation test
    # valid_rows, rejected_rows = validate_data(test_df)

    # # 5. Print test results
    # print("Test valid rows:", len(valid_rows))
    # print("Test rejected rows:", len(rejected_rows))