# AI-Powered Weather Intelligence & Forecast Analytics

An end-to-end weather intelligence platform monitoring **Nagpur, Pune, Bangalore, Hyderabad and Mumbai**. Built for a data analytics, data engineering and data science portfolio.

The Streamlit application connects to PostgreSQL; real Open-Meteo API data is ingested automatically. Historical verification uses a fixed 24-hour lead forecast and ERA5 reanalysis, rather than comparing revised forecasts with themselves. No synthetic weather readings or static charts are used in the application. **Version 2 integrates Live Climate Impact Intelligence into the same Streamlit application and PostgreSQL database.**

[Open the live dashboard](https://ai-weather-intelligence-sanika.streamlit.app/)

## Dashboard experience

- Overview brings together current conditions, city cards, seven forecast dates, an interactive India map, and an hourly temperature and rain-chance chart. Missing forecast values are marked unavailable.
- Live Weather includes a taller map, UV and daylight metrics, an hourly outlook, and city comparisons.
- Use the floating Assistant on any page for weather and climate questions. It keeps the conversation as you navigate.

## Architecture

![Weather intelligence architecture](docs/architecture.svg)

| Stage | Responsibility |
|---|---|
| Open-Meteo Forecast API | Model current conditions, hourly/daily forecasts |
| Open-Meteo Archive API (ERA5) | Historical reference temperature, humidity, rain and wind |
| Open-Meteo Previous Runs API | Archived hourly rain predictions at a fixed 24-hour lead |
| Python ingestion worker | Scheduling, retries, validation, normalization, deduplication, audit logs |
| PostgreSQL | Typed weather facts, immutable forecast snapshots, audit history and verification view |
| Analytics engine | City comparisons, 7-day calendar rolling sums, MAE, RMSE, bias, robust MAD flags |
| Open-Meteo CAMS air-quality API | Current model PM2.5, PM10, US AQI, NO₂, O₃, CO |
| Climate TRACE v7 | Monthly CO₂ inventory estimates by verified urban-area ID and sector |
| Climate modelling | Seasonal harmonic Ridge regression using chronological training/calibration/test splits |
| Streamlit | Nine dashboard pages, five Climate Impact sections, shared assistant and report exports |

## Upgrade an existing installation

Replace the application source with this updated project but **keep your existing .env and PostgreSQL database**. Do not recreate or drop the database. The SQL migration is additive and creates the climate tables automatically. From the existing activated virtual environment, run:

```powershell
pip install -r requirements.txt
python -m weather.ingest --full
streamlit run app.py
```

The initial climate backfill fetches 1991 to the latest available reference date and monthly emissions from 2021. Allow several minutes; the API providers may rate-limit requests. Run the scheduler as before in a separate terminal. If an API fails, previously committed source records remain accessible and the audit explains the failed job.

## Quick start (Windows / VS Code)

Python 3.11+ and PostgreSQL 16+ recommended. A free Open-Meteo connection is sufficient for personal/non-commercial development. Review the provider's terms before deployment.

1. Install PostgreSQL and create the database in pgAdmin Query Tool or psql:

   ```sql
   CREATE DATABASE weather;
   ```

2. Open this project folder in VS Code, then run in PowerShell:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   Copy-Item .env.example .env
   ```

3. Open `.env` and change `DATABASE_URL` to your actual PostgreSQL user/password, e.g.:

   ```dotenv
   DATABASE_URL=postgresql://postgres:YOUR_PASSWORD@localhost:5432/weather
   REFRESH_MINUTES=60
   HISTORY_DAYS=90
   EMISSIONS_REFRESH_DAYS=7
   ```

   URL-encode reserved characters in the password. Do not commit `.env`. If your local port differs, change 5432. The application creates its schema and seeds the five city coordinates automatically.

4. Run a first full ingestion. The climate backfill can take several minutes.

   ```powershell
   python -m weather.ingest --full
   ```

5. Start the dashboard in a second terminal:

   ```powershell
   streamlit run app.py
   ```

6. For automatic refreshes, run the worker in a separate terminal and leave it running:

   ```powershell
   python -m weather.ingest --schedule
   ```

   The live weather and CAMS APIs are fetched every 60 minutes by default. Historical climate and weather endpoints refresh daily; Climate TRACE inventory refreshes every 7 days (configurable via `EMISSIONS_REFRESH_DAYS`), or all sources on `--full`. Climate models generate one 90-day run per city/metric per date. The open dashboard refreshes its database view every minute. Stop the processes with Ctrl+C.

### Docker alternative

Copy `.env.example` to `.env`, then:

```bash
docker compose up --build
```

Open http://localhost:8501. PostgreSQL persists via a named volume. The worker starts automatically. This is a local development configuration: change default credentials before wider use. The Compose deployment has not been run in the build workspace.

## Pages and analytical questions

| Page | Purpose |
|---|---|
| Overview | Current weather, monitored-city map, sunrise/sunset, UV/rain probability, hourly and daily forecast, executive summary and pipeline KPIs |
| Live Weather | Selected city and current comparisons |
| Forecast Analytics | Matched forecast/reference rain, 7-day rolling sums, MAE/RMSE trend by city, signed bias and city scorecard |
| Weather Trends | Temperature, humidity, rainfall and wind across selected cities and dates |
| Anomaly Detection | Statistical deviations with prior median, threshold, coverage |
| Climate Impact | Overview, live monitoring, climate trends, emissions and future scenarios |
| Reports | PDF analytical brief and downloadable CSVs |
| Data Pipeline Health | API source status, record totals, last refresh, missing fields, invalid fields, duplicate timestamps, historical audit |
| Settings | Time zone, provider and configuration |

## Live Climate Impact Intelligence

![Climate impact architecture](docs/climate_architecture.svg)

### Sources and definitions

- **ERA5 daily reanalysis:** Open-Meteo archive, fixed ERA5 model, 1991 onward, daily temperature mean/min/max, rain, total precipitation and mean humidity. The last six days are excluded to allow archive availability. This is a gridded reference, not station observations.
- **Climate normals:** complete calendar-month temperature means and rainfall sums compared with the same month in 1991–2020 (at least 25 complete baseline months). Month-to-date rain compares exactly the same elapsed days. Warm anomaly frequency uses daily calendar-day normals and a +2°C threshold; only near-complete years are included. Complete seasons: Jan–Feb, Mar–May, Jun–Sep, Oct–Dec. Seasonal temperature is day-weighted.
- **CAMS air quality:** latest current model output, hourly valid time, PM2.5/PM10/NO₂/O₃/CO in µg/m³ and US AQI (not CPCB AQI). A three-hour freshness rule excludes stale values from rankings; history accumulates after installation. It is not local monitoring-station data.
- **Climate TRACE v7**: 2021 onward monthly CO₂ estimates, gas=`co2`, sectors=`all_no_forest`; the official urban-area IDs are Nagpur `ghs-fua_8952`, Pune `ghs-fua_7617`, Mumbai `ghs-fua_7163`, Bengaluru `ghs-fua_9099`, Hyderabad `ghs-fua_9045`. Source quantities are metric tonnes, displayed in Mt when appropriate (1 Mt = 1,000,000 tonnes). Estimates reflect the provider's functional urban areas, not necessarily municipal boundaries. The monthly totals and sectors are stored separately; no double-counting or arbitrary city allocation. The latest **shared** reporting month is used for cross-city comparisons. Sector breakdown excludes forestry and land use; these are modelled estimates and do not measure emissions in real time. See [Climate TRACE data](https://climatetrace.org/data) and [methodology](https://climatetrace.org/methodology).
- CO₂ emissions are not atmospheric concentration and PM2.5 concentration is not emitted PM2.5 mass. Correlations between matched monthly ERA5 temperature and CO₂ estimates are descriptive, not causal.

### Prediction method

The statistical model fits a scikit-learn Ridge regression to annual calendar harmonics and a regularized time trend. Each city/indicator uses up to 10 years of data; an initial training block, a separate one-year calibration block, and a final one-year chronological test block prevent evaluation leakage. At least three initial training years and near-complete calibration and test years are required. Test MAE, RMSE, signed bias, monthly-mean benchmark MAE and empirical interval coverage are stored. The final model refits on all available recent reference values, then predicts 90 dates starting tomorrow. Display horizons: 7, 30 or 90 days. Rain and humidity values respect physical bounds. The interval is the central 80% empirical residual interval from the calibration block, not a guaranteed confidence interval; observed test coverage may be lower. The model's daily rainfall outputs are seasonal expectations, not reliable event timing; for operational weather guidance use the existing Weather Forecast pages.

A seasonal baseline can outperform Ridge; the dashboard exposes both so users can judge skill honestly. No multi-decade climate projections, local causal claims, or CO₂ predictions are made. Proper climate projections require emissions scenarios and physical coupled models.

### Verified real-data integration (21 December 2026)

| Dataset / result | Count |
|---|---:|
| ERA5 climate history (1991-01-01 to 2026-12-15) | 65,665 city-days |
| CAMS current air-quality snapshots | 5 |
| Climate TRACE totals + sector estimates (2021–Sep 2026) | 3,450 rows |
| Seasonal model evaluation runs | 15 |
| Prediction rows, 5 cities × 3 metrics × 90 days | 1,350 |
| Updated integrated ingestion jobs | 35 / 35 successful |

Example observed analytical outputs: November 2026 Bangalore mean temperature +1.02°C versus its 1991–2020 November normal, rainfall -33.2 mm versus normal. September 2026 Mumbai urban-area estimated CO₂ was 2.57 Mt (+3.2% YoY); combined latest common month was 7.80 Mt across five provider urban areas (inventory estimates, excluding forestry/land use). Sample outputs include actual calculated baseline comparisons, air snapshot, monthly CO₂ records, prediction rows, held-out model scores, climate assistant examples and the combined PDF report. They are not inputs/fake data for the application.

## Verification methodology

- The Previous Runs API returns hourly `rain_previous_day1`: predicted rain for each valid hour at a **fixed 24-hour offset**.
- Historical reference rain comes from ERA5 hourly `rain`. Both use Asia/Kolkata timestamps. Sum exactly 24 unique, non-null hourly entries to form a city-day. Exclude partial days, null rain values and unmatched dates.
- ERA5 is **model-based reanalysis, not on-site station or rain-gauge measurement**. The label "actual" in internal CSV/SQL means verification reference. A six-day delay is applied for historical availability. Rain excludes the separate forecast showers/snow variables; probability refers to all precipitation, not rain amount.
- The archive provides coverage at a fixed lead; the live hourly and daily forecasts are saved as separate fetched-at snapshots for future operational evaluation.
- Metrics, in millimetres: error = forecast − reference; MAE = mean absolute error; RMSE = square root of mean squared error; bias = mean signed error. Positive bias indicates overforecast, negative bias indicates underforecast. Sample size and evaluation dates are visible.
- Rolling comparisons use 7 consecutive matched calendar dates. Gaps remain null. MAE and RMSE are based on daily errors, not on differences of 7-day sums.
- Weather anomaly detection uses the preceding 30 calendar days (minimum 21 valid values). Threshold = max(3 × 1.4826 × median absolute deviation, minimum practical deviation). Minimums: 2 mm rainfall, 2°C temperature, 10 percentage points humidity. Rainfall is one-sided (high rain); temperature and humidity are two-sided. This is descriptive statistical detection, not a causal or meteorological warning.

## Data quality rules

- Missing source values stay NULL; no zero-fill or fabricated readings.
- Range checks: humidity/cloud cover/probability 0–100%; non-negative rain, wind and visibility; plausible temperature, UV, direction and pressure. WMO codes validated against supported codes.
- Temperature min must not exceed max. Malformed array lengths reject the source transaction. Repeated timestamps are skipped and counted. Hourly aggregates require all 24 local hours; a missing field makes that aggregate NULL.
- PostgreSQL primary keys prevent duplicates. Expected existing rows are logged separately from payload duplicates. Each city/source commits independently; API failures preserve previously stored data. Source timestamps distinguish valid time from ingestion time.
- HTTP retry and connection timeouts protect against transient failures. PostgreSQL advisory locking prevents overlapping refresh jobs. Partial data and stale reads are explicitly labelled. Current readings older than three hours are excluded from assistant rankings.
- Historical days and archived lead forecasts are inserted once; provider revisions are deliberately not overwritten. To implement revision-aware evaluation, add a version timestamp to historical records.
- Audit `rows_received` counts source time entries; `rows_written` counts newly stored rows. Daily aggregation means they need not match.

## Assistant: data-grounded by design

Open **Assistant** at the bottom right of any dashboard page. Rule-based intent routing works without a model credential. Optional Gemini natural-language classification maps a user's question to a small allowlist of intents and cities; it never generates SQL or weather numbers. The application calculates the answer from retrieved PostgreSQL records and formats the explanation deterministically. If the Gemini call fails, the local router remains available. This intentionally trades broad conversation for factual traceability.

Enable the optional integration with your own `GEMINI_API_KEY` and available `GEMINI_MODEL` in `.env`. Only the question is sent to Gemini for classification; no database rows or credentials are included in the prompt. Optional Gemini calls were not exercised in this build because no API credential was provided.

Examples:
- What's happening with the weather today?
- Which city is currently the hottest?
- Compare Pune and Nagpur weather.
- Why is rainfall unusual this week?
- How accurate were the previous rainfall forecasts?
- Should we expect heavy rainfall in the coming days?
- Which city has the greatest temperature anomaly?
- How has rainfall changed this month?
- What are the predicted temperature trends for Pune?
- How are carbon emissions changing?
- Compare the climate indicators of Nagpur and Mumbai.

Executive summaries are likewise generated from the actual calculations; no predetermined example results are presented as current weather.

## Original weather verification sample (21 December 2026)

Live data retrieval and PostgreSQL integration were exercised against all five cities. At the time of the run:

| Measurement | Result |
|---|---:|
| Successful city/source pipeline jobs | 15 / 15 |
| Current model records | 5 |
| Hourly forecast rows | 840 |
| Daily forecast rows | 35 |
| Historical daily reference rows | 450 |
| Archived 24-hour lead daily forecast rows | 460 |
| Matched verification city-days | 435 |
| Evaluation dates | 20 Sep – 15 Dec 2026 |
| Rainfall MAE | 0.73 mm |
| Rainfall RMSE | 2.48 mm |
| Forecast bias | −0.36 mm |

**Interview insight:** Bangalore had a higher rainfall forecast error (MAE 1.92 mm, RMSE 4.80 mm) than the other monitored cities during this specific period, while the pooled forecast bias showed slight underforecasting. The error magnitude depends on weather variability and the chosen reference; this is not a universal prediction-quality claim. All five cities had zero accumulated reference rain in the latest seven complete days.

Actual exported records, the generated PDF and the computed summary are in [docs/sample_outputs](docs/sample_outputs/). These are archived demonstration outputs, NOT a source for the running application.

To regenerate from a real running dashboard:

```bash
pip install playwright
python -m playwright install chromium
# start the app on port 8501, then set SCREENSHOT_URL=http://localhost:8501
python scripts/capture.py
python scripts/capture_climate.py
```

The screenshot helper uses the installed Playwright Chromium by default; set `CHROMIUM_BINARY` if using a separate Chrome binary.

## Tests

```bash
python -m unittest discover -s tests -v
```

Nineteen unit tests cover original validation and verification, climate period matching, emissions deduplication, model time-order and intervals. The Streamlit smoke test is set up to check all nine pages, five climate sections, and questions submitted through the floating assistant. To run it, populate PostgreSQL and run:

```bash
python scripts/smoke_test.py
```

## Repository structure

```text
app.py                  Dashboard, navigation and interactions
weather/
  config.py             Environment, cities and time zone
  db.py                 PostgreSQL connection and retrieval
  ingest.py             API ingestion, scheduler, audit
  validation.py         Data-quality rules and deduplication
  analytics.py          Summary, anomaly and error functions
  assistant.py          Grounded assistant and optional AI router
  climate_ingest.py     ERA5 climate, CAMS and Climate TRACE ETL
  climate_analytics.py  Normals, anomalies, matched periods and statistics
  climate_model.py      Seasonal Ridge regression, benchmark and intervals
  climate_ui.py         Integrated five-section Climate Impact view
  climate_assistant.py  Data-grounded climate intent handlers
  reports.py            Combined weather and climate PDF export
  ui.py                 Reusable cards, map and visual styling
sql/schema.sql          Tables, primary keys, indices, views
tests/                  Unit tests
scripts/                Smoke test and screenshot utilities
docs/                   Architecture and real sample exports
compose.yaml            Optional DB/worker/dashboard stack
```

## Publish to GitHub

Create an empty repository named `AI-Powered-Weather-Intelligence` in your GitHub account (do not initialize with a README). From the project folder:

```bash
git init
git add .
git commit -m "Build weather intelligence and forecast analytics platform"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/AI-Powered-Weather-Intelligence.git
git push -u origin main
```

Alternatively use GitHub Desktop. Never upload `.env`, database credentials or API tokens. Once published, add screenshots in the README and link your live deployment if you host it.

## Data sources and limitations

- [Open-Meteo Weather Forecast](https://open-meteo.com/en/docs)
- [Historical Weather API (ERA5)](https://open-meteo.com/en/docs/historical-weather-api)
- [Previous Runs API](https://open-meteo.com/en/docs/previous-runs-api)
- [Gemini API](https://ai.google.dev/gemini-api/docs)
- Geographic outline: [world.geo.json](https://github.com/johan/world.geo.json), derived from Natural Earth. Simplified illustrative boundaries; no external map tiles required.
- Current conditions and predictions are model-derived; do not interpret the application as an official storm warning or safety advisory.
- [Open-Meteo CAMS Air Quality](https://open-meteo.com/en/docs/air-quality-api): model-derived US AQI and concentrations, not CPCB station data.
- [Climate TRACE API v7](https://api.climatetrace.org/v7/docs): modelled CO₂ estimates (CC BY 4.0, source inventory date/area retained).
- Statistical anomaly detection and seasonal Ridge scenarios are separate. Optional Gemini performs only intent classification; numerical explanations and summaries are deterministic.
- For production, configure secrets, authentication, HTTPS, retention policies, migrations, monitoring and backups. The current project is a local portfolio application.

**Portfolio author:** Sanyuj Rathod
