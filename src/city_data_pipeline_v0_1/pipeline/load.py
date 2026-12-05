"""Load stage: write raw, staging and final layers into PostgreSQL.

Flow (all in one transaction, so a failure leaves the database unchanged):
    raw JSON files  -> raw.raw_api_responses          (insert, skip duplicates)
    valid rows      -> staging.staging_valid_data      (replaced every run)
    rejected rows   -> staging.staging_rejected_data   (kept, never thrown away)
    staging         -> final.cities / weather / air_quality
                       (upsert: ON CONFLICT (city, observed_at) DO UPDATE)
"""

import hashlib
import json
import os
from datetime import datetime
from importlib.resources import files as package_files

import psycopg
from dotenv import load_dotenv
from psycopg.types.json import Jsonb

from city_data_pipeline_v0_1.pipeline.transform import read_data, transform_data

load_dotenv()

DB_CONNECT_TIMEOUT_SECONDS = 10

AIR_QUALITY_COLUMNS = [
    "co",
    "no2",
    "o3",
    "so2",
    "pm2_5",
    "pm10",
    "us_epa_index",
    "gb_defra_index",
]


def get_connection():
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise ValueError("DATABASE_URL is missing")
    # Never wait forever for the database (each address is tried for 10 s)
    return psycopg.connect(database_url, connect_timeout=DB_CONNECT_TIMEOUT_SECONDS)


def create_schema(conn):
    """Create the raw, staging and final layers if they do not exist yet."""
    schema_sql = (
        package_files("city_data_pipeline_v0_1") / "sql" / "schema.sql"
    ).read_text(encoding="utf-8")
    conn.execute(schema_sql)


def to_records(df):
    """DataFrame -> list of plain dicts (NaN -> None, datetimes -> ISO strings)."""
    return json.loads(df.to_json(orient="records", date_format="iso"))


# =====================================================================
# RAW layer
# =====================================================================


def response_hash(data):
    """Same hash as the existing rows: sha256 of the JSON with sorted keys."""
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def fetched_at_from_path(file):
    """'2026-12-03/riyadh_12-59-41.json' -> 2026-12-03 12:59:41 (local time)."""
    try:
        date_part = file.parent.name
        time_part = file.stem.rsplit("_", 1)[1]
        naive = datetime.strptime(f"{date_part} {time_part}", "%Y-%m-%d %H-%M-%S")
        return naive.astimezone()
    except (IndexError, ValueError):
        return datetime.now().astimezone()


def load_raw(conn, raw_files):
    inserted = 0
    with conn.cursor() as cur:
        for file in raw_files:
            with open(file, "r", encoding="utf-8") as f:
                data = json.load(f)
            city = data.get("location", {}).get("name") or file.stem.split("_")[0]
            cur.execute(
                """
                INSERT INTO raw.raw_api_responses
                    (city, fetched_at, response_data, response_hash)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (response_hash) DO NOTHING
                """,
                (city, fetched_at_from_path(file), Jsonb(data), response_hash(data)),
            )
            inserted += cur.rowcount
    return inserted


# =====================================================================
# STAGING layer
# =====================================================================


def load_staging_valid(conn, valid_rows):
    # Staging holds only the current batch, so it is cleared first
    conn.execute("TRUNCATE staging.staging_valid_data")

    if valid_rows.empty:
        return 0

    # One row per natural key (city + time); the newest raw file wins
    batch = valid_rows.sort_values("source_file").drop_duplicates(
        subset=["city", "observed_at_utc"], keep="last"
    )

    aq_columns = [c for c in AIR_QUALITY_COLUMNS if c in batch.columns]
    rows = []
    for record in to_records(batch):
        air_quality = {c: record[c] for c in aq_columns if record[c] is not None}
        rows.append(
            (
                record["city"],
                record["region"],
                record["country"],
                record["latitude"],
                record["longitude"],
                record["observed_at_utc"],
                record["temperature_c"],
                record["humidity"],
                record["wind_speed_kph"],
                record["pressure_mb"],
                Jsonb(air_quality),
            )
        )

    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO staging.staging_valid_data
                (city, region, country, latitude, longitude, observed_at,
                 temperature_c, humidity, wind_kph, pressure_mb, air_quality)
            VALUES (%s, %s, %s, %s, %s, %s::timestamptz,
                    %s, %s, %s, %s, %s)
            """,
            rows,
        )
    return len(rows)


def load_staging_rejected(conn, rejected_rows):
    """Store rejected rows with their reason; the same record is stored only once."""
    if rejected_rows.empty:
        return 0

    inserted = 0
    with conn.cursor() as cur:
        for record in to_records(rejected_rows):
            cur.execute(
                """
                INSERT INTO staging.staging_rejected_data (city, original_record)
                SELECT %(city)s, %(record)s
                WHERE NOT EXISTS (
                    SELECT 1 FROM staging.staging_rejected_data
                    WHERE original_record = %(record)s
                )
                """,
                {"city": record.get("city"), "record": Jsonb(record)},
            )
            inserted += cur.rowcount
    return inserted


# =====================================================================
# FINAL layer (upserts)
# =====================================================================

UPSERT_CITIES = """
INSERT INTO final.cities (city, region, country, latitude, longitude)
SELECT DISTINCT ON (city, country)
       city, region, country, latitude, longitude
FROM staging.staging_valid_data
ORDER BY city, country, observed_at DESC
ON CONFLICT (city, country) DO UPDATE SET
    region    = EXCLUDED.region,
    latitude  = EXCLUDED.latitude,
    longitude = EXCLUDED.longitude
"""

UPSERT_WEATHER = """
INSERT INTO final.weather
    (city_id, observed_at, temperature_c, humidity, wind_kph, pressure_mb)
SELECT c.city_id, s.observed_at, s.temperature_c, s.humidity,
       s.wind_kph, s.pressure_mb
FROM staging.staging_valid_data s
JOIN final.cities c
  ON c.city = s.city AND c.country IS NOT DISTINCT FROM s.country
ON CONFLICT (city_id, observed_at) DO UPDATE SET
    temperature_c = EXCLUDED.temperature_c,
    humidity      = EXCLUDED.humidity,
    wind_kph      = EXCLUDED.wind_kph,
    pressure_mb   = EXCLUDED.pressure_mb
"""

UPSERT_AIR_QUALITY = """
INSERT INTO final.air_quality
    (city_id, observed_at, co, no2, o3, so2, pm2_5, pm10)
SELECT c.city_id, s.observed_at,
       (s.air_quality ->> 'co')::numeric,
       (s.air_quality ->> 'no2')::numeric,
       (s.air_quality ->> 'o3')::numeric,
       (s.air_quality ->> 'so2')::numeric,
       (s.air_quality ->> 'pm2_5')::numeric,
       (s.air_quality ->> 'pm10')::numeric
FROM staging.staging_valid_data s
JOIN final.cities c
  ON c.city = s.city AND c.country IS NOT DISTINCT FROM s.country
ON CONFLICT (city_id, observed_at) DO UPDATE SET
    co    = EXCLUDED.co,
    no2   = EXCLUDED.no2,
    o3    = EXCLUDED.o3,
    so2   = EXCLUDED.so2,
    pm2_5 = EXCLUDED.pm2_5,
    pm10  = EXCLUDED.pm10
"""


def load_final(conn):
    counts = {}
    for name, sql in [
        ("cities", UPSERT_CITIES),
        ("weather", UPSERT_WEATHER),
        ("air_quality", UPSERT_AIR_QUALITY),
    ]:
        counts[name] = conn.execute(sql).rowcount
    return counts


# =====================================================================
# Entry point
# =====================================================================


def load_data(valid_rows, rejected_rows, raw_files=None):
    if raw_files is None:
        raw_files = read_data()

    with get_connection() as conn:  # commits on success, rolls back on error
        create_schema(conn)
        raw_count = load_raw(conn, raw_files)
        valid_count = load_staging_valid(conn, valid_rows)
        rejected_count = load_staging_rejected(conn, rejected_rows)
        final_counts = load_final(conn)

    print("\n============== LOAD REPORT ==============")
    print(f"raw.raw_api_responses      new rows: {raw_count}")
    print(f"staging.staging_valid_data     rows: {valid_count}")
    print(f"staging.staging_rejected_data  new rows: {rejected_count}")
    for table, count in final_counts.items():
        print(f"final.{table:<22} upserted: {count}")
    print("=========================================")

    return {
        "raw": raw_count,
        "staging_valid": valid_count,
        "staging_rejected": rejected_count,
        **{f"final_{k}": v for k, v in final_counts.items()},
    }


def main():
    valid_rows, rejected_rows = transform_data()
    load_data(valid_rows, rejected_rows)


if __name__ == "__main__":
    main()
