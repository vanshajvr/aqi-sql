# aqi-sql

### Delhi's air, read through 120,000 days of sensor data

[![CI](https://github.com/vanshajvr/aqi-sql/actions/workflows/ci.yaml/badge.svg)](https://github.com/vanshajvr/aqi-sql/actions/workflows/ci.yaml)

**[Live site](https://aqi-sql.onrender.com/)** · **[Tableau dashboard](https://public.tableau.com/app/profile/vanshaj.verma/viz/DelhiAirQuality_17982814420790/Dashboard)** · **[Read the findings](FINDINGS.md)** · [The SQL](queries/) · [Download the data](https://aqi-sql.onrender.com/download/delhi-air-quality.zip)

Every winter, Delhi's air turns grey and the arguments start: is it the stubble
fires, the traffic, the crackers, the cold? This project takes government
monitoring data from 2015 to 2026, joins it to the weather and to satellite
fire counts, and tries to work out how much each of those really contributes,
and whether anything has improved. All of the analysis is in SQL.

| The live site | The Tableau dashboard |
|---|---|
| [![The live site's home page](docs/img/site-home.png)](https://aqi-sql.onrender.com/) | [![The Tableau Public dashboard](docs/img/tableau-dashboard.png)](https://public.tableau.com/app/profile/vanshaj.verma/viz/DelhiAirQuality_17982814420790/Dashboard) |

The site runs on Render's free tier, so the first visit after a quiet spell
can take up to a minute to open.

## What I found

- **Winter smog is mostly the weather.** PM2.5 was "Very Poor" or worse on
  **88% of December days**, yet December is only 8–18% above what its weather
  alone predicts: the air near the ground gets shallow, like a lid.
- **Crop burning is a four-week burst.** From late October to mid-November,
  PM2.5 runs up to **2.1× what the weather predicts**, and 2.3× when the wind
  blows from Punjab after heavy burning.
- **PM2.5 is regional; traffic pollution is local.** The dirtiest station has
  1.6× the PM2.5 of the cleanest but **4.4× the NO2**, and the 2020 lockdown
  cut NO2 far more than PM2.5.
- **It can be turned into a warning.** A "bad air tomorrow" rule warned before
  **69% of first bad days** with under 4 false alerts a month. It failed its
  pre-registered test on post-2020 data, and the write-up says so, then
  passed a third unseen period (81%).
- **It isn't measurably better yet.** Over eight winters, pollution for the
  same weather shows **no clear trend** since 2018, even though satellite crop
  fires fell about 90%.
- **Beyond Delhi, the monitors are the question.** Official monitors put six
  northern-plain cities at about **35% of Delhi's** winter PM2.5; an
  independent model puts them at about 93%.

The headline numbers have 95% intervals. What they mean for policy, and what
I'm less sure about, is in **[FINDINGS.md](FINDINGS.md)**.

## What's in it

- **[The live site](https://aqi-sql.onrender.com/)**: the air near you right
  now with a "bad air tomorrow?" alert, an hour-by-hour India map of monitors
  against a pollution model, the findings as short chapters, tools to explore
  any station, and a download of the cleaned data.
  [Every page →](docs/SITE.md)
- **[The Tableau dashboard](https://public.tableau.com/app/profile/vanshaj.verma/viz/DelhiAirQuality_17982814420790/Dashboard)**:
  the key results on one page, built from the
  [BI exports](exports/README.md).
- **[The findings memo](FINDINGS.md)**: the analysis written up, with its
  caveats.

## How it's built

```
 CPCB monitors (Kaggle, CPCB, OpenAQ) ─┐
 ERA5 weather · NASA crop fires ───────┼─► clean + load ─► SQLite ─► 32 SQL queries ─► site, API, exports
                                       │
 Live: OpenAQ + forecasts ─────────────┴─► GitHub Action every 4 hours ─► live log, India map, alert
```

- **The SQL does the thinking.** Every ranking, comparison and weather
  adjustment is a `.sql` file in [`queries/`](queries/), each answering one
  question and tested on small hand-made databases. Python only loads data and
  draws charts.
- **Tests are written down before the data is seen.** The plans in
  [`analysis_plans/`](analysis_plans/) are committed before the results, and
  failures are reported as failures.
- **Messy data is handled in the open**: copied columns, sensors reading 10×
  too high and years of missing data, each found, fixed and documented.
- **Stack:** SQLite, Python (pandas), FastAPI, Plotly, MapLibre, Docker on
  Render, GitHub Actions, Tableau Public.

## Run it

```bash
pip install -r requirements.txt -r api/requirements.txt
mkdir -p data/raw && cp data/seed/*.csv data/raw/
python3 fetch_data.py && python3 build_dashboard.py
python3 -m uvicorn api.main:app --port 8000   # http://localhost:8000
```

Every script, the tests and the project layout: [docs/RUNNING.md](docs/RUNNING.md).

## Go deeper

| | |
|---|---|
| [FINDINGS.md](FINDINGS.md) | The write-up: what it means, and what I'm less sure about |
| [docs/METHOD.md](docs/METHOD.md) | How it works, what was wrong with the data, all 32 queries, known limitations |
| [docs/SITE.md](docs/SITE.md) | Every page of the live site |
| [docs/RUNNING.md](docs/RUNNING.md) | Every script, and where things live |
| [docs/ROADMAP.md](docs/ROADMAP.md) | What I'd test next |
| [analysis_plans/](analysis_plans/) | The pre-registered tests |
| [exports/](exports/README.md) | CSVs for Tableau or Power BI, and the Tableau guide |

## Credits

Air-quality data: Central Pollution Control Board (CPCB), via
[Kaggle](https://www.kaggle.com/datasets/rohanrao/air-quality-data-in-india),
[OpenAQ](https://openaq.org/) and CPCB's data portal.
Weather: ERA5 reanalysis and forecasts via [Open-Meteo](https://open-meteo.com/). Headlines: Google News. Fires:
NASA FIRMS VIIRS active-fire data. Map tiles:
© OpenStreetMap contributors. India Map: CAMS global forecasts (Copernicus
Atmosphere Monitoring Service) and weather via Open-Meteo (CC BY 4.0), monitors
via OpenAQ; state boundaries from the
[DataMeet](https://github.com/datameet/maps) India community (CC BY 4.0), simplified.
