# Method

How the data gets from source to site, what was wrong with it, every query, and the known limitations.

[← Back to the README](../README.md) · [The site](SITE.md) · [Running it](RUNNING.md) · [Future scope](ROADMAP.md)

**On this page:** [How it works](#how-it-works) · [The data, and what was wrong with it](#the-data-and-what-was-wrong-with-it) · [The queries](#the-queries) · [Known limitations](#known-limitations)

## How it works

Every Delhi finding on the site takes the same path, from source to site:

1. **Air monitors.** It starts with CPCB, the government network that measures
   Delhi's air. Its daily station readings come from Kaggle up to June 2020 and
   from CPCB's own portal after that. OpenAQ fills days that both miss.
2. **Weather and fires.** Wind, rain, temperature and mixing height (how deep
   the layer of air near the ground is) come from ERA5, through Open-Meteo.
   Crop-fire counts come from NASA FIRMS satellites. With them,
   the queries can compare days with similar weather.
3. **Cleaning.** `fetch_data.py` removes the sensor faults listed below and
   loads everything into one SQLite database.
4. **32 SQL queries.** Each one answers a single question, such as "what happens
   to PM2.5 around Diwali?". The rankings, comparisons and weather
   adjustments all happen here.
5. **This site.** `build_dashboard.py` turns the answers into charts and pages,
   once, when the site is built.

Two things skip the SQL because they change every hour. **Latest Readings** asks
OpenAQ and the Open-Meteo forecast directly. The **India Map** combines
monitors with CAMS, a pollution model that estimates the places between them.

### The same path, with the file names

```
 Kaggle CPCB data ───┐
 OpenAQ (2020-26) ───┤
 CPCB (2020-26) ─────┤
 Open-Meteo weather ─┼─► fetch_data.py ──► SQLite ──► 32 SQL queries ──┬─► build_dashboard.py ──► site/*.html
 NASA FIRMS fires ───┘    (clean + load)        │                      └─► FastAPI ──► /api/* (map, raw query results)
                                                └─► build_download.py ──► cleaned-data zip (/download/)

 Live: OpenAQ (hourly) + Open-Meteo forecast ──► FastAPI (in memory) ──► Latest Readings + "bad air tomorrow?" alert
                                            └──► record_live.py (scheduled GitHub Action) ──► live-data branch

 Map:  OpenAQ monitors + CAMS model + wind ──► build_map_data.py (same Action) ──► map-data branch ──► Map page
```

### Three design choices

- **The SQL does the thinking.** Every aggregation, ranking, comparison and
  weather adjustment is a `.sql` file in [`queries/`](../queries/). Python only
  loads data and draws charts.
- **Each query answers one question**, explains its choices in a header
  comment, and has tests built on small hand-made databases where the right
  answer is known in advance.
- **The history is static; the live board isn't.** The history never changes,
  so the database and charts are built once, at Docker build time. A small
  FastAPI service serves the pages, the station map and every query as JSON,
  and fetches the live readings and forecast on demand, holding them only in
  memory. A scheduled GitHub Action keeps a permanent copy (see Latest
  readings in [SITE.md](SITE.md)).

## The data, and what was wrong with it

### Sources

| What | Where from | Years |
|---|---|---|
| Daily station readings (CPCB, the government network) | [Kaggle](https://www.kaggle.com/datasets/rohanrao/air-quality-data-in-india) | 2015 – June 2020 |
| The same stations, daily | CPCB's own portal, downloaded by hand | 2020–2026 |
| Gap filling | [OpenAQ](https://openaq.org/)'s archive | 2020–2026 |
| Weather: mixing height, wind, rain, temperature | ERA5 reanalysis, via the [Open-Meteo archive](https://open-meteo.com/en/docs/historical-weather-api) | 2015–2026 |
| Crop-fire counts, Punjab and northern Haryana | [NASA FIRMS](https://firms.modaps.eosdis.nasa.gov/) (VIIRS satellite) | Stubble seasons 2015–2025 |

All three reading sources are combined in one view, `readings_all`, with one
value per station-day. Every analysis uses PM2.5, because the official AQI
stops in 2020.

### What was wrong, and the fix

Real sensor data is messy. Here's what the project found and how it handles it:

| Problem | What I did |
|---|---|
| The network grew from 8 stations (2015) to 37 (2018), so a "city average" meant different things in different years | City-wide days need ≥5 stations; trends compare only stations present in both years; station rankings use network days (2018–2026, when at least 80% of stations report) |
| Punjabi Bagh's PM10 column was a copy of its PM2.5 on 95% of days (caught because the two averages matched, which is physically impossible) | Detected by a rule in `fetch_data.py`; that station's PM10 is excluded |
| Three stations reported CO 10× too high in early 2015, and two spiked in April 2018 | Station-months with a median above 5 mg/m³ are blanked (314 readings, <1%) |
| Punjabi Bagh's ozone read 5–30× the network (daily means up to 963 µg/m³) for most of 2015–2020 | Station-months with an O3 median above 150 µg/m³ are blanked (about 1% of ozone readings) |
| East Arjun Nagar logged 1,553 readings, all with no AQI | Dropped |
| Counting each station's reading separately let one bad day count up to 37 times | Every "share of days" counts city-days |
| OpenAQ labels some CO, NO2 and SO2 feeds with the wrong units (e.g. "ppb" on values that are clearly mg/m³) | Units decided from magnitudes against the Kaggle era, rules documented in `prepare_openaq.py` |
| OpenAQ has **no Delhi data from November 2022 to February 2025**, is missing most of February 2022, and has only about 30% of station-days for mid-2020 to 2021 | CPCB's own daily records fill it; they match OpenAQ (PM2.5 r 0.96, median difference 1.1%) and are used for every day they cover from July 2020 ([pre-registered](../analysis_plans/cpcb_gap_preregistration.md); the 2020–21 download matches the official data at r 0.998). A stand-in monitor tried first failed its test ([plan](../analysis_plans/backfill_preregistration.md)) |
| The weather record has **no mixing height for January–June 2024** (ERA5 on Open-Meteo, and four other models checked) | 2023–24's weather adjustment covers November–December only, and alert days without a forecast are left out, both written down before the affected results were computed |

## The queries

32 queries in [`queries/`](../queries/), grouped by the question they serve.
The number is the file name (`queries/13_*.sql`).

### The basics: levels, rankings and coverage

| # | Question | Technique |
|---|---|---|
| 01 | What's each station's 7- and 30-day trend? | `AVG() OVER (ROWS BETWEEN …)` |
| 02 | Which stations are worst each month? *(API only)* | `RANK()` vs `DENSE_RANK()` |
| 03 | Is this month better than a year ago, for the same stations? | Self-join on station + year − 1, gap check |
| 04 | How often is the city Very Poor or Severe, by season? | Station-days rolled up to city-days |
| 05 | What share of each station's days fall in each PM2.5 category? | `CASE` buckets + window totals |
| 06 | How do stations rank over a fair, common window? | Layered CTEs, `ROW_NUMBER()` |
| 08 | How complete is the record, per station and year? | Coverage audit |
| 10 | Is each pollutant regional or local? | Median via `ROW_NUMBER()` / `COUNT() OVER` |
| 11 | How often does PM2.5 break India's and WHO's limits? | City-day threshold counts |
| 16 | Which stations are *consistently* among the worst? | Monthly `RANK()` with eligibility rules |
| 22 | What's the long-run monthly trend, 2015–2026? | Station-month roll-up across three sources, coverage flagged |
| 23 | Each station's 7- and 30-day rolling PM2.5, 2015–2026 | **Calendar** windows (`RANGE` over `julianday`) with minimum readings, weekly sampling |
| 28 | Each station's PM2.5, year by year (the map's time slider) | Station-year means with a coverage rule; part years and the incomplete current year flagged |

### Why winter is worst: weather, smoke and festivals

| # | Question | Technique |
|---|---|---|
| 07 | What happens to PM2.5 around each year's actual Diwali? | `VALUES` CTE of dates, `julianday()` offsets |
| 12 | Why is winter worst? | Pollution joined to weather by month |
| 13 | Which weeks are dirtier than their weather explains? | Same-weather baseline from `CASE` buckets |
| 18 | Does crop-fire smoke from Punjab reach Delhi? | Satellite fire counts × wind direction, `NTILE()` thirds, Diwali weeks excluded |
| 20 | Did burning fall, and did the smoke window clear? | Fire counts next to weather-adjusted smoke-window PM2.5, by year |
| 27 | Did crop burning move out of the satellite's view? | Day vs night detections per season, pre-registered verdict computed in SQL |

### Natural experiment: the 2020 lockdown

| # | Question | Technique |
|---|---|---|
| 09 | What did the 2020 lockdown remove, pollutant by pollutant? | Unpivot + difference-in-differences |
| 14 | Was the lockdown's weather unusual? | Windowed weather comparison |
| 15 | The lockdown effect, adjusted for weather | Weather-matched expected values |

### Is it getting better?

| # | Question | Technique |
|---|---|---|
| 19 | Is Delhi's winter air better than before 2020? | Two sources unioned, fixed 12-station panel, weather-adjusted ratio |
| 21 | How did each station change, 2018–19 to 2025–26? | Equal 12-month windows, coverage rule, CPCB first with OpenAQ filling missing station-days |
| 25 | Is winter air better than before 2020, over eight winters? | Three sources, one per day; 19's panel picked from 19's own data; weather-adjusted ratio per winter |

### The "bad air tomorrow" alert

| # | Question | Technique |
|---|---|---|
| 17 | Which rule should trigger a "bad air tomorrow" alert? | `LEAD()` next-day pairs, precision / recall / first-bad-day recall, train/test split |
| 24 | Does the alert rule still work on years it never saw? | Rules translated to PM2.5, scored on two unseen periods against pre-registered criteria |
| 26 | Does the alert rule work in the gap years? | 24's rules on CPCB data for Nov 2022 – Jan 2025, days without a weather forecast excluded |

### Beyond Delhi: the northern plain

| # | Question | Technique |
|---|---|---|
| 29 | Is winter smog Delhi's problem, or the whole northern plain's? | 19 cities on common days only, steady-station panels, pre-registered |
| 30 | How much of the plain's extra pollution is the weather? | Same-weather buckets across cities, geometric means |
| 31 | Are Delhi's bad days bad elsewhere too? | 15-day calendar-window anomalies, correlation written out in SQL |
| 32 | Does the stubble-season excess show up across the plain? | Query 13's baseline, city by city |

## Known limitations

- **"Then vs now" is eight winters on 12 stations**, from three sources
  stitched together (each checked against the previous one). That rules out a
  large improvement, not a small one, and 2023–24's weather adjustment covers
  only November–December.
- **Weather is one grid point** over central Delhi. That's fine for
  city-wide patterns, but too coarse for street-level effects.
- **Query 01's rolling averages count rows, not calendar days**, so across a
  gap its "7-day" window can stretch further (tested and documented). It's
  kept for the API; the dashboard uses query 23, which uses true calendar
  windows and never bridges a gap.
- **Latest readings come from OpenAQ**, because CPCB's live API (data.gov.in)
  stopped accepting connections. The server fetches them (`api/latest.py`,
  key in `OPENAQ_API_KEY`) and caches them for 30 minutes. The 24-hour view
  needs one request per station, so on a cold start it can take up to a
  minute to appear (OpenAQ allows 60 requests a minute); the latest hour
  shows straight away.
- **The live log has gaps in its first weeks.** GitHub starts scheduled
  Actions 2–17 hours late, so with one run a day (until mid-December 2026)
  some days have no alert call, and about half the calls were made after the
  day they predict had begun. The recorder now runs several times a day and
  keeps the last call made before midnight. Each row says how old its readings
  were and how far ahead its forecast was; only calls made in advance count
  towards the real-forecast score.
