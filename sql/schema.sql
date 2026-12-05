-- City Data Pipeline: database layers (raw -> staging -> final)
-- Run once before the first load:
--   psql "$DATABASE_URL" -f sql/schema.sql
-- Safe to re-run: every object uses IF NOT EXISTS.


-- =====================================================
-- Schemas
-- =====================================================
CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS final;


-- =====================================================
-- RAW layer: API responses stored as-is
-- =====================================================
CREATE TABLE IF NOT EXISTS raw.raw_api_responses (
    id            BIGSERIAL PRIMARY KEY,
    city          VARCHAR(100) NOT NULL,
    fetched_at    TIMESTAMPTZ  NOT NULL DEFAULT now(),
    response_data JSONB        NOT NULL,
    response_hash TEXT
);

-- Same response is stored only once
CREATE UNIQUE INDEX IF NOT EXISTS unique_raw_response_hash
    ON raw.raw_api_responses (response_hash);


-- =====================================================
-- STAGING layer: latest validated / rejected batch
-- =====================================================
CREATE TABLE IF NOT EXISTS staging.staging_valid_data (
    city          VARCHAR(100) NOT NULL,
    region        VARCHAR(100),
    country       VARCHAR(100),
    latitude      NUMERIC,
    longitude     NUMERIC,
    observed_at   TIMESTAMPTZ  NOT NULL,
    temperature_c NUMERIC,
    humidity      INTEGER,
    wind_kph      NUMERIC,
    pressure_mb   NUMERIC,
    air_quality   JSONB,
    -- Natural key: city + observation time
    CONSTRAINT uq_staging_valid_city_observed_at UNIQUE (city, observed_at)
);

CREATE TABLE IF NOT EXISTS staging.staging_rejected_data (
    id              BIGSERIAL PRIMARY KEY,
    city            VARCHAR(100),
    rejected_at     TIMESTAMPTZ DEFAULT now(),
    original_record JSONB NOT NULL
);


-- =====================================================
-- FINAL layer: normalized tables with history
-- =====================================================
CREATE TABLE IF NOT EXISTS final.cities (
    city_id   BIGSERIAL PRIMARY KEY,
    city      VARCHAR(100) NOT NULL,
    region    VARCHAR(100),
    country   VARCHAR(100),
    latitude  NUMERIC,
    longitude NUMERIC,
    CONSTRAINT cities_city_country_key UNIQUE (city, country)
);

CREATE TABLE IF NOT EXISTS final.weather (
    weather_id    BIGSERIAL PRIMARY KEY,
    city_id       BIGINT      NOT NULL REFERENCES final.cities (city_id),
    observed_at   TIMESTAMPTZ NOT NULL,
    temperature_c NUMERIC,
    humidity      INTEGER,
    wind_kph      NUMERIC,
    pressure_mb   NUMERIC,
    CONSTRAINT weather_city_id_observed_at_key UNIQUE (city_id, observed_at)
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
    CONSTRAINT air_quality_city_id_observed_at_key UNIQUE (city_id, observed_at)
);
