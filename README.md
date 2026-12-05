# City Data Pipeline

An ETL pipeline that collects current **weather and air-quality data for ten Saudi cities** from [WeatherAPI](https://www.weatherapi.com/), cleans and validates it with Pandas, and loads it into **PostgreSQL** through raw, staging and final layers.

![Python](https://img.shields.io/badge/Python-3.12+-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16+-4169E1?logo=postgresql&logoColor=white)
![Status](https://img.shields.io/badge/status-v0.1-blue)

> **Status: version 0.1.** Extract, transform, validation and load are implemented. Scheduling and automated tests are next (see [Roadmap](#roadmap)).

## Problem Statement

Weather and air-quality readings change throughout the day, and an API only returns the current value. To analyse trends across cities, the data has to be collected regularly, kept in its original form, and then cleaned and stored in a consistent structure. This project builds that pipeline step by step.

## Objectives

- Collect temperature, humidity, wind speed, pressure and air quality (PM2.5, PM10, CO, NO2, O3, SO2) for Riyadh, Jeddah, Dammam, Makkah, Madinah, Abha, Tabuk, Hail, Jazan and Buraidah.
- Keep the raw responses unchanged, so later stages can be re-run without calling the API again.
- Never throw bad data away: invalid rows go to a rejected table, with the reason.
- Make every load safe to re-run (upserts on a natural key).
- Handle network failures and rate limits without losing the whole run.
- Keep secrets out of the code and the repository.

## Technologies

| Area | Tools |
|---|---|
| Language | Python 3.12+ |
| HTTP and retries | requests, tenacity |
| Transformation | pandas, pyarrow (Parquet) |
| Database | PostgreSQL, psycopg 3 |
| Configuration | python-dotenv (`.env`) |
| Environment | uv |
| Code quality | Ruff, Black, mypy, pytest (dev dependencies) |

## Architecture

```mermaid
flowchart LR
    A[WeatherAPI<br/>current.json + AQI] -->|retry + backoff<br/>timeouts, 429/5xx| B[Extract]
    B --> C[(data/raw/YYYY-MM-DD/<br/>city_HH-MM-SS.json)]
    C --> D[Transform<br/>pandas]
    D --> E{Validate}
    E -->|valid| F[(staging.staging_valid_data)]
    E -->|rejected + reason| G[(staging.staging_rejected_data)]
    C --> R[(raw.raw_api_responses)]
    F -->|upsert<br/>ON CONFLICT DO UPDATE| H[(final.cities<br/>final.weather<br/>final.air_quality)]
```

### 1. Extract — [`pipeline/extract.py`](src/city_data_pipeline_v0_1/pipeline/extract.py)

1. Loads `WEATHER_API_KEY` from `.env` and stops with a clear error if it is missing.
2. Queries each city **by coordinates** (see [`pipeline/cities.py`](src/city_data_pipeline_v0_1/pipeline/cities.py)). Querying by name was unreliable: `Hail` returned Hailar (China) and `Jazan` returned a town in Iran.
3. Every request has a 15-second timeout. Timeouts, connection errors, `429 Too Many Requests` and `5xx` errors are retried up to 3 times with exponential backoff (1–10 s).
4. Waits 1 second between cities to stay under the free-plan rate limit.
5. Saves each raw JSON response to `data/raw/<date>/<city>_<time>.json` **before** parsing it. A failing city is logged and skipped.

### 2. Transform and validate — [`pipeline/transform.py`](src/city_data_pipeline_v0_1/pipeline/transform.py)

1. Reads all raw files (except archived ones in `data/raw/old/`) and flattens the nested JSON with `pd.json_normalize`.
2. Renames columns (e.g. `current_temp_c` → `temperature_c`) and uses a stable city name, whatever the API calls it.
3. Fixes types (`to_datetime`, `to_numeric`).
4. Converts units: wind km/h → m/s, pressure mb → kPa, local observation time → UTC. Imperial columns are dropped.
5. Validates every row: required columns, missing values, numeric types, ranges (humidity 0–100, lat/lon, wind direction 0–360…), non-negative values, datetimes, 0/1 flags, country = Saudi Arabia, and **returned location within 50 km of the requested city**.
6. Splits rows into valid and rejected. Each rejected row gets a `rejection_reason`. Both sets are saved to `data/cleaned/*.parquet`.

### 3. Load — [`pipeline/load.py`](src/city_data_pipeline_v0_1/pipeline/load.py)

Runs in **one transaction**, so a failure leaves the database unchanged. The layers are defined in [`sql/schema.sql`](src/city_data_pipeline_v0_1/sql/schema.sql) and created automatically if missing.

| Layer | Table | What it holds | How it is written |
|---|---|---|---|
| raw | `raw.raw_api_responses` | Every API response as JSONB | Insert; duplicates skipped by `response_hash` (sha256) |
| staging | `staging.staging_valid_data` | Cleaned rows of the current batch | Truncated and reloaded each run |
| staging | `staging.staging_rejected_data` | Rejected rows + reason | Insert; the same record is stored once |
| final | `final.cities` | One row per city | Upsert on `(city, country)` |
| final | `final.weather` | Weather per city and time | Upsert on natural key `(city_id, observed_at)` |
| final | `final.air_quality` | Air quality per city and time | Upsert on natural key `(city_id, observed_at)` |

The final tables use `INSERT ... ON CONFLICT (city_id, observed_at) DO UPDATE`, so running the pipeline twice never creates duplicates. Corrected values simply update the existing row.

## Project Structure

```text
saudi-city-data-pipeline/
├── src/city_data_pipeline_v0_1/
│   ├── __init__.py          # command entry point (all / extract / transform / load)
│   ├── pipeline/
│   │   ├── cities.py        # the 10 cities: stable names and coordinates
│   │   ├── extract.py       # API calls with retries, raw JSON storage
│   │   ├── transform.py     # flatten, rename, types, units, validation
│   │   └── load.py          # raw / staging / final layers in PostgreSQL
│   └── sql/
│       └── schema.sql       # DDL for the three layers
├── data/                    # raw/ and cleaned/ created at runtime (git-ignored)
├── .env.example             # required environment variables
├── pyproject.toml
└── uv.lock
```

## Installation

Requires [uv](https://docs.astral.sh/uv/), a running PostgreSQL server and a free WeatherAPI key.

```bash
git clone https://github.com/Re7absu/saudi-city-data-pipeline.git
cd saudi-city-data-pipeline
uv sync
cp .env.example .env     # then fill in your own values
```

`.env` needs:

```text
WEATHER_API_KEY=your_api_key_here
DATABASE_URL=postgresql://user:password@127.0.0.1:5432/weather_db
```

> Tip: use `127.0.0.1` instead of `localhost`. On Windows, `localhost` may try IPv6 (`::1`) first and wait for the connection timeout before falling back.

## How to Run

From the repository root:

```bash
uv run city-data-pipeline-v0-1             # full run: extract -> transform -> load
uv run city-data-pipeline-v0-1 extract     # only call the API and save raw JSON
uv run city-data-pipeline-v0-1 transform   # only clean and validate saved files
uv run city-data-pipeline-v0-1 load        # transform saved files and load them
```

Example output of a full run:

```text
Saved: data/raw/2026-12-05/riyadh_20-35-53.json
Riyadh : Temperature = 21.6°C, Humidity = 34%
...
========== DATA QUALITY REPORT ==========
Total rows: 30
Valid rows: 28
Rejected rows: 2
...
============== LOAD REPORT ==============
raw.raw_api_responses      new rows: 10
staging.staging_valid_data     rows: 26
staging.staging_rejected_data  new rows: 2
final.weather                upserted: 26
final.air_quality            upserted: 26
=========================================
```

## Features

- Raw-first storage: responses are saved to disk and to the raw layer before any parsing.
- Retries with exponential backoff for network errors, rate limits (429) and server errors (5xx). Every request and database connection has a timeout.
- Coordinate-based queries plus a distance check, so a wrong location never reaches the final tables.
- Rejected rows are kept with a reason instead of being dropped.
- Idempotent loads: upserts on the natural key (city + observation time).
- Secrets read from `.env`, which is excluded by `.gitignore`.

## Roadmap

- [x] Extract: collect raw weather and air-quality data with retries
- [x] Transform: flatten, rename, fix types, convert units
- [x] Validate: ranges, missing values, location checks, rejected rows with reasons
- [x] Load: raw, staging and final layers in PostgreSQL with upserts
- [ ] Schedule the pipeline to run regularly
- [ ] Add tests (mocked API responses) and replace `print` with logging

## License

Released under the [MIT License](LICENSE).
