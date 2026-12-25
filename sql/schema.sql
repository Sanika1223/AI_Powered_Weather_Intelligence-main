CREATE TABLE IF NOT EXISTS cities (
    city text PRIMARY KEY, latitude double precision NOT NULL, longitude double precision NOT NULL
);
CREATE TABLE IF NOT EXISTS current_weather (
    city text REFERENCES cities, valid_at timestamptz NOT NULL, fetched_at timestamptz NOT NULL,
    temperature double precision, humidity double precision CHECK(humidity BETWEEN 0 AND 100),
    feels_like double precision, weather_code integer, cloud_cover double precision CHECK(cloud_cover BETWEEN 0 AND 100),
    pressure double precision, wind_speed double precision CHECK(wind_speed>=0),
    wind_direction double precision, visibility double precision, uv_index double precision,
    PRIMARY KEY(city,valid_at)
);
CREATE TABLE IF NOT EXISTS hourly_forecast (
    city text REFERENCES cities, fetched_at timestamptz NOT NULL, valid_at timestamptz NOT NULL,
    temperature double precision, weather_code integer, rain_probability double precision CHECK(rain_probability BETWEEN 0 AND 100),
    PRIMARY KEY(city,fetched_at,valid_at)
);
CREATE TABLE IF NOT EXISTS daily_forecast (
    city text REFERENCES cities, fetched_at timestamptz NOT NULL, valid_date date NOT NULL,
    temperature_max double precision, temperature_min double precision, weather_code integer,
    rain_mm double precision CHECK(rain_mm>=0), rain_probability double precision CHECK(rain_probability BETWEEN 0 AND 100),
    uv_index double precision, sunrise timestamptz, sunset timestamptz,
    PRIMARY KEY(city,fetched_at,valid_date)
);
CREATE TABLE IF NOT EXISTS historical_daily (
    city text REFERENCES cities, valid_date date NOT NULL, fetched_at timestamptz NOT NULL,
    temperature_mean double precision, temperature_max double precision, temperature_min double precision,
    humidity_mean double precision, rain_mm double precision CHECK(rain_mm>=0), wind_mean double precision,
    PRIMARY KEY(city,valid_date)
);
CREATE TABLE IF NOT EXISTS archived_forecast_daily (
    city text REFERENCES cities, valid_date date NOT NULL, lead_hours integer NOT NULL CHECK(lead_hours=24),
    fetched_at timestamptz NOT NULL, rain_mm double precision NOT NULL CHECK(rain_mm>=0),
    PRIMARY KEY(city,valid_date,lead_hours)
);
CREATE TABLE IF NOT EXISTS pipeline_runs (
    id bigserial PRIMARY KEY, city text REFERENCES cities, source text NOT NULL, started_at timestamptz NOT NULL,
    finished_at timestamptz NOT NULL, status text NOT NULL CHECK(status IN ('success','partial','failed')),
    rows_received integer NOT NULL, rows_written integer NOT NULL, missing_fields integer NOT NULL,
    invalid_fields integer NOT NULL, duplicates integer NOT NULL, skipped_existing integer NOT NULL,
    message text NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS pipeline_runs_recent ON pipeline_runs(started_at DESC);
CREATE INDEX IF NOT EXISTS hourly_valid ON hourly_forecast(city,valid_at,fetched_at DESC);
CREATE INDEX IF NOT EXISTS daily_valid ON daily_forecast(city,valid_date,fetched_at DESC);
CREATE OR REPLACE VIEW latest_current AS
SELECT DISTINCT ON(city) * FROM current_weather ORDER BY city, valid_at DESC, fetched_at DESC;
CREATE OR REPLACE VIEW rainfall_verification AS
SELECT h.city,h.valid_date,f.lead_hours,f.rain_mm AS forecast_mm,h.rain_mm AS actual_mm,
       f.rain_mm-h.rain_mm AS error_mm
FROM historical_daily h JOIN archived_forecast_daily f USING(city,valid_date)
WHERE h.rain_mm IS NOT NULL AND f.rain_mm IS NOT NULL;

-- Climate Impact migration: additive and safe for the original database.
CREATE TABLE IF NOT EXISTS climate_daily (
    city text NOT NULL REFERENCES cities, valid_date date NOT NULL, fetched_at timestamptz NOT NULL,
    temperature_mean double precision, temperature_min double precision, temperature_max double precision,
    rainfall_mm double precision CHECK(rainfall_mm>=0), precipitation_mm double precision CHECK(precipitation_mm>=0),
    humidity_mean double precision CHECK(humidity_mean BETWEEN 0 AND 100),
    source text NOT NULL DEFAULT 'ERA5 reanalysis',
    PRIMARY KEY(city,valid_date)
);
CREATE TABLE IF NOT EXISTS environmental_indicators (
    city text NOT NULL REFERENCES cities, valid_at timestamptz NOT NULL, fetched_at timestamptz NOT NULL,
    pm25 double precision CHECK(pm25>=0), pm10 double precision CHECK(pm10>=0), us_aqi double precision CHECK(us_aqi>=0),
    no2 double precision CHECK(no2>=0), ozone double precision CHECK(ozone>=0), co double precision CHECK(co>=0),
    source text NOT NULL DEFAULT 'Open-Meteo CAMS model',
    PRIMARY KEY(city,valid_at)
);
CREATE TABLE IF NOT EXISTS climate_emissions (
    city text NOT NULL REFERENCES cities, period date NOT NULL, sector text NOT NULL, fetched_at timestamptz NOT NULL,
    tonnes_co2 double precision NOT NULL CHECK(tonnes_co2>=0), area_id text NOT NULL, area_name text NOT NULL,
    source text NOT NULL DEFAULT 'Climate TRACE v7',
    estimate_type text NOT NULL DEFAULT 'modelled inventory estimate',
    PRIMARY KEY(city,period,sector,fetched_at)
);
CREATE TABLE IF NOT EXISTS climate_prediction_runs (
    city text NOT NULL REFERENCES cities, metric text NOT NULL, issued_on date NOT NULL,
    generated_at timestamptz NOT NULL, training_end date NOT NULL, model text NOT NULL,
    train_n integer NOT NULL, calibration_n integer NOT NULL, test_n integer NOT NULL,
    test_start date NOT NULL, test_end date NOT NULL,
    mae double precision NOT NULL, rmse double precision NOT NULL, bias double precision NOT NULL,
    baseline_mae double precision NOT NULL, interval_coverage double precision NOT NULL,
    PRIMARY KEY(city,metric,issued_on)
);
CREATE TABLE IF NOT EXISTS climate_predictions (
    city text NOT NULL, metric text NOT NULL, issued_on date NOT NULL, valid_date date NOT NULL,
    predicted double precision NOT NULL, lower_bound double precision NOT NULL, upper_bound double precision NOT NULL,
    normal double precision, anomaly double precision,
    PRIMARY KEY(city,metric,issued_on,valid_date),
    FOREIGN KEY(city,metric,issued_on) REFERENCES climate_prediction_runs(city,metric,issued_on),
    CHECK(lower_bound<=predicted AND predicted<=upper_bound)
);
CREATE INDEX IF NOT EXISTS climate_emission_latest ON climate_emissions(city,period,fetched_at DESC);
CREATE OR REPLACE VIEW latest_environmental AS
    SELECT DISTINCT ON(city) * FROM environmental_indicators ORDER BY city,valid_at DESC;
CREATE OR REPLACE VIEW latest_emissions AS
    SELECT e.* FROM climate_emissions e WHERE fetched_at=(SELECT max(fetched_at) FROM climate_emissions WHERE city=e.city AND period=e.period);
CREATE OR REPLACE VIEW latest_climate_predictions AS
    SELECT p.* FROM climate_predictions p WHERE issued_on=(SELECT max(issued_on) FROM climate_predictions WHERE city=p.city AND metric=p.metric);
CREATE OR REPLACE VIEW latest_climate_prediction_runs AS
    SELECT DISTINCT ON(city,metric) * FROM climate_prediction_runs ORDER BY city,metric,issued_on DESC;
