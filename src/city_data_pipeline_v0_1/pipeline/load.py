
import json
import hashlib
from pathlib import Path
from datetime import datetime, timezone
import pandas as pd
from psycopg.types.json import Jsonb
from .database import get_connection





# Project paths
BASE_DIR = Path(__file__).resolve().parents[3]
RAW_DIR = BASE_DIR / "data" / "raw"
CLEANED_DIR = BASE_DIR / "data" / "cleaned"
VALID_FILE = CLEANED_DIR / "weather_cleaned.parquet"
REJECTED_FILE = CLEANED_DIR / "weather_rejected.parquet"


def load_raw_data():

    files = list(RAW_DIR.rglob("*.json"))

    if not files:
        raise FileNotFoundError(f"No JSON files found in {RAW_DIR}")

    inserted = 0
    skipped = 0

    with get_connection() as conn:
        with conn.cursor() as cur:

            for file in files:

                # Read original JSON file
                with open(file, "r", encoding="utf-8") as f:
                    data = json.load(f)

                # Extract city
                city = data.get("location", {}).get("name")

                if not city:
                    raise ValueError(f"City not found in {file.name}")

                # Fetch timestamp
                fetched_at = datetime.now(timezone.utc)

                # Generate response hash
                response_hash = hashlib.sha256(
                    json.dumps(
                        data,
                        sort_keys=True
                    ).encode("utf-8")
                ).hexdigest()

                # Insert RAW data
                cur.execute(
                    """
                    INSERT INTO raw.raw_api_responses
                    (city, fetched_at, response_data, response_hash)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (response_hash)
                    DO NOTHING
                    """,
                    (city, fetched_at, Jsonb(data), response_hash)
                )

                if cur.rowcount == 1:
                    inserted += 1
                else:
                    skipped += 1

    print(f"Inserted records: {inserted}")
    print(f"Skipped duplicates: {skipped}")







def to_db_value(value):
    """Convert pandas/numpy values to Python values for PostgreSQL."""

    if pd.isna(value):
        return None

    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()

    if hasattr(value, "item"):
        return value.item()

    return value


def to_json_value(value):
    """Convert values to JSON-compatible Python values."""

    value = to_db_value(value)

    if isinstance(value, datetime):
        return value.isoformat()

    return value


def load_staging_valid():

    if not VALID_FILE.exists():
        raise FileNotFoundError(f"File not found: {VALID_FILE}")

    valid_df = pd.read_parquet(VALID_FILE)

    processed= 0

    air_quality_columns = [
        "co",
        "no2",
        "o3",
        "so2",
        "pm2_5",
        "pm10",
        "us_epa_index",
        "gb_defra_index"
    ]

    with get_connection() as conn:
        with conn.cursor() as cur:

            # Replace previous staging valid snapshot
            cur.execute(
                "DELETE FROM staging.staging_valid_data"
            )

            for _, row in valid_df.iterrows():

                # Build air quality JSON
                air_quality = {
                    column: to_json_value(row[column])
                    for column in air_quality_columns
                    if column in row.index
                    and pd.notna(row[column])
                }

                air_quality_value = (
                    Jsonb(air_quality) if air_quality else None
                )

                cur.execute(
                    """
                    INSERT INTO staging.staging_valid_data (
                        city,
                        region,
                        country,
                        latitude,
                        longitude,
                        observed_at,
                        temperature_c,
                        humidity,
                        wind_kph,
                        pressure_mb,
                        air_quality
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)

                    ON CONFLICT (city, observed_at)
                    DO UPDATE SET
                        region = EXCLUDED.region,
                        country = EXCLUDED.country,
                        latitude = EXCLUDED.latitude,
                        longitude = EXCLUDED.longitude,
                        temperature_c = EXCLUDED.temperature_c,
                        humidity = EXCLUDED.humidity,
                        wind_kph = EXCLUDED.wind_kph,
                        pressure_mb = EXCLUDED.pressure_mb,
                        air_quality = EXCLUDED.air_quality
                    """,
                    (
                        to_db_value(row["city"]),
                        to_db_value(row["region"]),
                        to_db_value(row["country"]),
                        to_db_value(row["latitude"]),
                        to_db_value(row["longitude"]),
                        to_db_value(row["observed_at"]),
                        to_db_value(row["temperature_c"]),
                        to_db_value(row["humidity"]),
                        to_db_value(row["wind_speed_kph"]),
                        to_db_value(row["pressure_mb"]),
                        air_quality_value
                    )
                )

                processed += 1

    print(f"Valid records processed: {processed}")


def load_staging_rejected():

    if not REJECTED_FILE.exists():
        raise FileNotFoundError(f"File not found: {REJECTED_FILE}")

    rejected_df = pd.read_parquet(REJECTED_FILE)

    inserted = 0

    with get_connection() as conn:
        with conn.cursor() as cur:

            # Replace previous staging rejected snapshot
            cur.execute(
                "DELETE FROM staging.staging_rejected_data"
            )

            for _, row in rejected_df.iterrows():

                original_record = {
                    column: to_json_value(value)
                    for column, value in row.items()
                }

                city = to_db_value(row["city"])
                rejected_at = datetime.now(timezone.utc)

                cur.execute(
                    """
                    INSERT INTO staging.staging_rejected_data (
                        city,
                        rejected_at,
                        original_record
                    )
                    VALUES (%s, %s, %s)
                    """,
                    (
                        city,
                        rejected_at,
                        Jsonb(original_record)
                    )
                )

                inserted += 1

    print(f"Rejected records loaded: {inserted}")


def load_staging_data():

    load_staging_valid()
    load_staging_rejected()


def load_final_data():

    with get_connection() as conn:
        with conn.cursor() as cur:

            # Cities: one row per (country, city), using the latest observation
            cur.execute(
                """
                INSERT INTO final.cities (
                    city,
                    region,
                    country,
                    latitude,
                    longitude
                )
                SELECT DISTINCT ON (country, city)
                    city,
                    region,
                    country,
                    latitude,
                    longitude
                FROM staging.staging_valid_data
                ORDER BY country, city, observed_at DESC

                ON CONFLICT (country, city)
                DO UPDATE SET
                    region = EXCLUDED.region,
                    latitude = EXCLUDED.latitude,
                    longitude = EXCLUDED.longitude
                """
            )
            cities_count = cur.rowcount

            # Weather
            cur.execute(
                """
                INSERT INTO final.weather (
                    city_id,
                    observed_at,
                    temperature_c,
                    humidity,
                    wind_kph,
                    pressure_mb
                )
                SELECT
                    c.city_id,
                    s.observed_at,
                    s.temperature_c,
                    s.humidity,
                    s.wind_kph,
                    s.pressure_mb
                FROM staging.staging_valid_data s
                JOIN final.cities c
                    ON c.city = s.city
                    AND c.country = s.country

                ON CONFLICT (city_id, observed_at)
                DO UPDATE SET
                    temperature_c = EXCLUDED.temperature_c,
                    humidity = EXCLUDED.humidity,
                    wind_kph = EXCLUDED.wind_kph,
                    pressure_mb = EXCLUDED.pressure_mb
                """
            )
            weather_count = cur.rowcount

            # Air quality (from the staging JSON column)
            cur.execute(
                """
                INSERT INTO final.air_quality (
                    city_id,
                    observed_at,
                    co,
                    no2,
                    o3,
                    so2,
                    pm2_5,
                    pm10
                )
                SELECT
                    c.city_id,
                    s.observed_at,
                    (s.air_quality ->> 'co')::numeric,
                    (s.air_quality ->> 'no2')::numeric,
                    (s.air_quality ->> 'o3')::numeric,
                    (s.air_quality ->> 'so2')::numeric,
                    (s.air_quality ->> 'pm2_5')::numeric,
                    (s.air_quality ->> 'pm10')::numeric
                FROM staging.staging_valid_data s
                JOIN final.cities c
                    ON c.city = s.city
                    AND c.country = s.country
                WHERE s.air_quality IS NOT NULL

                ON CONFLICT (city_id, observed_at)
                DO UPDATE SET
                    co = EXCLUDED.co,
                    no2 = EXCLUDED.no2,
                    o3 = EXCLUDED.o3,
                    so2 = EXCLUDED.so2,
                    pm2_5 = EXCLUDED.pm2_5,
                    pm10 = EXCLUDED.pm10
                """
            )
            air_quality_count = cur.rowcount

    print(f"Final cities processed: {cities_count}")
    print(f"Final weather processed: {weather_count}")
    print(f"Final air quality processed: {air_quality_count}")



    



if __name__ == "__main__":
    load_raw_data()
    load_staging_data()
    load_final_data()