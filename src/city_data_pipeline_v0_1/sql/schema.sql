-- City Data Pipeline: database layers (raw -> staging -> final)
-- Safe to run many times: every object is created only if it does not exist.

-- =====================================================================
-- RAW layer: every API response exactly as received (the safety net)
-- =====================================================================
CREATE SCHEMA IF NOT EXISTS raw;

CREATE TABLE IF NOT EXISTS raw.raw_api_responses (
    id            BIGSERIAL PRIMARY KEY,
    city          VARCHAR      NOT NULL,
    fetched_at    TIMESTAMPTZ  NOT NULL DEFAULT now(),
    response_data JSONB        NOT NULL,
    -- sha256 of the JSON with sorted keys; stops the same file being stored twice
    response_hash TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS unique_raw_response_hash
    ON raw.raw_api_responses (response_hash);

-- =====================================================================
-- STAGING layer: cleaned and validated rows from the latest run
-- =====================================================================
CREATE SCHEMA IF NOT EXISTS staging;

CREATE TABLE IF NOT EXISTS staging.staging_valid_data (
    city          VARCHAR      NOT NULL,
    region        VARCHAR,
    country       VARCHAR,
    latitude      NUMERIC,
    longitude     NUMERIC,
    observed_at   TIMESTAMPTZ  NOT NULL,
    temperature_c NUMERIC,
    humidity      INTEGER,
    wind_kph      NUMERIC,
    pressure_mb   NUMERIC,
    air_quality   JSONB,
    CONSTRAINT uq_staging_valid_city_observed_at UNIQUE (city, observed_at)
);

-- Rows that failed validation are kept here instead of being thrown away
CREATE TABLE IF NOT EXISTS staging.staging_rejected_data (
    id              BIGSERIAL PRIMARY KEY,
    city            VARCHAR,
    rejected_at     TIMESTAMPTZ DEFAULT now(),
    original_record JSONB NOT NULL
);

-- =====================================================================
-- FINAL layer: clean tables used for analysis
-- =====================================================================
CREATE SCHEMA IF NOT EXISTS final;

CREATE TABLE IF NOT EXISTS final.cities (
    city_id   BIGSERIAL PRIMARY KEY,
    city      VARCHAR NOT NULL,
    region    VARCHAR,
    country   VARCHAR,
    latitude  NUMERIC,
    longitude NUMERIC,
    UNIQUE (city, country)
);

-- Natural key: city + observation time
CREATE TABLE IF NOT EXISTS final.weather (
    weather_id    BIGSERIAL PRIMARY KEY,
    city_id       BIGINT      NOT NULL REFERENCES final.cities (city_id),
    observed_at   TIMESTAMPTZ NOT NULL,
    temperature_c NUMERIC,
    humidity      INTEGER,
    wind_kph      NUMERIC,
    pressure_mb   NUMERIC,
    UNIQUE (city_id, observed_at)
);

CREATE TABLE IF NOT EXISTS final.air_quality (
    air_quality_id BIGSERIAL PRIMARY KEY,
    city_id        BIGINT      NOT NULL REFERENCES final.cities (city_id),
    observed_at    TIMESTAMPTZ NOT NULL,
    co             NUMERIC,
    no2            NUMERIC,
    o3             NUMERIC,
    so2            NUMERIC,
    pm2_5          NUMERIC,
    pm10           NUMERIC,
    UNIQUE (city_id, observed_at)
);
