# City Data Pipeline

An end-to-end data pipeline that collects current **weather and air-quality data for ten Saudi cities** from [WeatherAPI](https://www.weatherapi.com/), cleans and validates it with Pandas, and loads it into **PostgreSQL** through raw, staging and final layers.

![Python](https://img.shields.io/badge/Python-3.12+-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Status](https://img.shields.io/badge/status-v0.1-blue)

> **Status: version 0.1.** Extract, transform and load are implemented. Scheduling, tests and logging are planned (see [Roadmap](#roadmap)).

## Problem Statement

Weather and air-quality readings change throughout the day, and an API only returns the current value. To analyse trends across cities, the data has to be collected regularly, kept in its original form, and then cleaned and stored in a consistent structure. This project builds that pipeline step by step.

## Objectives

- Collect temperature, humidity, wind speed and air quality (PM2.5, PM10, CO, NO2, O3, SO2) for Riyadh, Jeddah, Dammam, Makkah, Madinah, Abha, Tabuk, Hail, Jazan and Buraidah.
- Keep the raw responses unchanged, so later stages can be re-run without calling the API again.
- Handle network failures without losing the whole run.
- Keep bad rows for inspection instead of throwing them away.
- Load data idempotently: re-running the pipeline never creates duplicates.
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
    A[WeatherAPI<br/>current.json + AQI] -->|requests + retries| B[Extract]
    B --> C[(data/raw/YYYY-MM-DD/<br/>city_HH-MM-SS.json)]
    C --> D[Transform + Validate]
    D --> E[(data/cleaned/<br/>weather_cleaned.parquet<br/>weather_rejected.parquet)]
    C --> F[(raw.raw_api_responses)]
    E --> G[(staging.staging_valid_data<br/>staging.staging_rejected_data)]
    G --> H[(final.cities<br/>final.weather<br/>final.air_quality)]
```

### 1. Extract

[`pipeline/extract.py`](src/city_data_pipeline_v0_1/pipeline/extract.py):

1. Loads `WEATHER_API_KEY` from the environment and stops with a clear error if it is missing.
2. Requests current weather with air quality for each city, with a 15-second timeout and a 1-second pause between cities.
3. On timeouts and connection errors, tries up to 3 times in total with exponential backoff (1–10 s), using tenacity.
4. Checks that the API returned the requested city and that the country is Saudi Arabia.
5. Saves each raw JSON response to `data/raw/<date>/<city>_<time>.json` **before** parsing it.

### 2. Transform and validate

[`pipeline/transform.py`](src/city_data_pipeline_v0_1/pipeline/transform.py):

1. Reads the **latest file for each city** from `data/raw/` (files under `data/raw/old/` are ignored).
2. Flattens the nested JSON with `pd.json_normalize` and renames columns to clear names (`temp_c` → `temperature_c`, ...).
3. Fixes types: timestamps to `datetime`, measurements to numeric.
4. Converts units: adds `wind_speed_ms` (wind speed in m/s, from km/h).
5. Validates every row: required fields, numeric values, valid ranges (humidity 0–100, latitude, wind direction, ...), non-negative values, valid timestamps and binary flags.
6. Writes valid rows to `data/cleaned/weather_cleaned.parquet` and rejected rows to `data/cleaned/weather_rejected.parquet`, then prints a data-quality report.

### 3. Load

[`pipeline/load.py`](src/city_data_pipeline_v0_1/pipeline/load.py) loads three layers (table definitions in [`sql/schema.sql`](sql/schema.sql)):

| Layer | Tables | How it is loaded |
|---|---|---|
| **raw** | `raw.raw_api_responses` | Every raw JSON response as `JSONB`. A SHA-256 hash of the response prevents storing the same response twice. |
| **staging** | `staging.staging_valid_data`, `staging.staging_rejected_data` | Replaced on every run with the latest batch from the Parquet files. Upsert on the natural key `(city, observed_at)`. |
| **final** | `final.cities`, `final.weather`, `final.air_quality` | Normalized tables built from staging with SQL. Upsert (`ON CONFLICT DO UPDATE`) on `(city, country)` and `(city_id, observed_at)`, so history accumulates without duplicates. |

## Project Structure

```text
saudi-city-data-pipeline/
├── src/city_data_pipeline_v0_1/
│   ├── __init__.py          # command entry point (runs extract)
│   └── pipeline/
│       ├── extract.py       # API extraction with retries, raw JSON storage
│       ├── transform.py     # flatten, clean, validate, write Parquet
│       ├── load.py          # load raw, staging and final layers
│       ├── database.py      # PostgreSQL connection from DATABASE_URL
│       └── check_parquet.py # quick look at the Parquet outputs
├── sql/
│   └── schema.sql           # creates the raw, staging and final tables
├── data/raw/                # created at runtime (git-ignored)
├── data/cleaned/            # created at runtime (git-ignored)
├── .env.example             # required environment variables
├── pyproject.toml
└── uv.lock
```

## Installation

Requires [uv](https://docs.astral.sh/uv/), a free WeatherAPI key and a PostgreSQL database.

```bash
git clone https://github.com/Re7absu/saudi-city-data-pipeline.git
cd saudi-city-data-pipeline
uv sync
cp .env.example .env     # then put your own API key and database URL in .env
```

Create the database tables once:

```bash
psql "$DATABASE_URL" -f sql/schema.sql
```

## How to Run

Run each stage from the repository root, in order:

```bash
uv run python -m city_data_pipeline_v0_1.pipeline.extract
uv run python -m city_data_pipeline_v0_1.pipeline.transform
uv run python -m city_data_pipeline_v0_1.pipeline.load
```

(`uv run city-data-pipeline-v0-1` is a shortcut for the extract stage.)

Example output of the transform stage:

```text
========== DATA QUALITY REPORT ==========
Total rows: 10
Valid rows: 10
Rejected rows: 0
Full duplicates: 0
City-Time duplicates: 0
=========================================
```

Check the result in PostgreSQL:

```sql
SELECT c.city, w.observed_at, w.temperature_c, a.pm2_5
FROM final.weather w
JOIN final.cities c USING (city_id)
LEFT JOIN final.air_quality a USING (city_id, observed_at)
ORDER BY c.city;
```

## Features

- Raw-first storage: responses are saved before any parsing, so nothing is lost if parsing fails.
- Automatic retries with exponential backoff and a timeout on every request.
- Validation with a data-quality report; bad rows are kept in a rejected file and table.
- Idempotent loads: hashing in the raw layer and upserts in staging and final.
- Three database layers: raw → staging → final.
- API key and database URL read from `.env`, which is excluded by `.gitignore`.

## Roadmap

- [x] Extract: collect raw weather and air-quality data with retries
- [x] Transform: flatten the JSON, rename columns, fix types and convert units
- [x] Validate: check ranges, missing values and duplicates; keep rejected rows
- [x] Load: raw, staging and final layers in PostgreSQL with upserts
- [ ] Schedule the pipeline to run regularly
- [ ] Add tests (mocked API responses) and replace `print` with logging

## License

Released under the [MIT License](LICENSE).
