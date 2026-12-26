# aqi-sql

### Delhi's air, read through 120,000 days of sensor data

[![CI](https://github.com/vanshajvr/aqi-sql/actions/workflows/ci.yaml/badge.svg)](https://github.com/vanshajvr/aqi-sql/actions/workflows/ci.yaml)

**[Live dashboard](https://aqi-sql.onrender.com/)** · **[Read the findings](FINDINGS.md)** · [Tableau dashboard](https://public.tableau.com/app/profile/vanshaj.verma/viz/DelhiAirQuality_17982814420790/Dashboard) · [The SQL](queries/) · [Download the data](https://aqi-sql.onrender.com/download/delhi-air-quality.zip)

Every winter, Delhi's air turns grey and the arguments start: is it the stubble
fires, the traffic, the crackers, the cold? This project takes government
monitoring data from 2015 to 2026, joins it to the weather and to satellite
fire counts, and tries to work out how much each of those really contributes,
and whether anything has improved. All of the analysis is in SQL.

---

## What I found

**Winter smog is mostly the weather.** In winter, the layer of air pollution
can spread into shrinks to about a third of its summer depth, like a lid
pressing down on the city. On **88% of December days** (2015–2026) PM2.5 was
"Very Poor" or worse, yet December is only 8–18% above what its weather alone
predicts.

**Crop burning is a four-week burst.** From late October to mid-November,
PM2.5 runs up to **2.1× what the weather predicts**. No other part of the year
comes close. Adding NASA satellite fire counts for eleven seasons, the days after a
season's heaviest burning run at **2.3× the weather prediction when the wind
blows from Punjab**, against 1.7× in other winds.

**The haze never really leaves.** In the eight complete years, PM2.5 broke
India's own 24-hour limit on **63% of days**, and met the WHO guideline on 8
days out of 2,922.

**PM2.5 is regional; traffic pollution is local.** The dirtiest station has
1.6× the PM2.5 of the cleanest, but **4.4× the NO2**. The 2020 lockdown
confirms it: NO2 fell 41–57%, PM2.5 only 20–47%, and about half the PM2.5
stayed with the city switched off.

**Jahangirpuri and Anand Vihar are the worst**, effectively tied on PM2.5
(2018–2026), and with Wazirpur they're among the city's 5 worst stations in
more than half of all months.

**And it can be turned into a warning.** Treating it as a product question,
"which rule should send a *bad air tomorrow* alert?", the obvious rule
("today was bad") never warns before the first bad day of a spell. A rule
combining "pollution building" with "low lid forecast" warned before **69% of
them** with under 4 false alerts a month, scored on years it wasn't tuned on.
On data from after 2020, it failed its pre-registered two-period test
(64%, then 40% of just 10 onsets), so the write-up reports a failure, then
passed a third unseen period added later (81% of 27).

**And it isn't measurably better yet.** Bringing the data forward to 2026
(CPCB's own records, with OpenAQ filling gaps, each checked before use) gives
eight winters, none missing. Severe winter days are rarer in most recent
winters, but by a trend rule fixed in advance, winter pollution for the same
weather shows **no clear trend** since 2018. And while satellite-detected
crop fires fell **about 90%**, Delhi's air in the smoke window didn't improve
relative to its weather. Fire counts make the problem look more solved than
the air does.

**Beyond Delhi, the monitors themselves are the question.** I compared 19 cities
over winter 2025–26, with the rules
[written down first](analysis_plans/india_winter_preregistration.md). Official
monitors put six northern-plain cities at about **35% of Delhi's PM2.5**, no
worse than the rest of India. But the same plain stations read **45% lower than
in winter 2021–22** (Delhi's: 13% lower), and an independent model puts those
cities at about 93% of Delhi. So the result is reported as what the monitors
say, not as proof that the plain's air is clean.

**And I checked how sure to be.** The headline numbers have 95% intervals
(block bootstrap over weeks, or over stations re-running the actual SQL).
They're in
[`results/confidence_intervals.csv`](results/confidence_intervals.csv).

What this means for policy, and what I'm less sure about, is in
**[FINDINGS.md](FINDINGS.md)**.

---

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

The same path, with the file names:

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

- **The SQL does the thinking.** Every aggregation, ranking, comparison and
  weather adjustment is a `.sql` file in [`queries/`](queries/). Python only
  loads data and draws charts.
- **Each query answers one question**, explains its choices in a header
  comment, and has tests built on small hand-made databases where the right
  answer is known in advance.
- **The history is static; the live board isn't.** The history never changes,
  so the database and charts are built once, at Docker build time. A small
  FastAPI service serves the pages, the station map and every query as JSON,
  and fetches the live readings and forecast on demand, holding them only in
  memory. A scheduled GitHub Action keeps a permanent copy (see Latest
  readings below).

## The data, and what was wrong with it

**Sources:** CPCB station readings via
[Kaggle](https://www.kaggle.com/datasets/rohanrao/air-quality-data-in-india)
(official government data, 2015–2020), the same stations for 2020–2026 from
CPCB's own portal (downloaded by hand: daily values per station), and
[OpenAQ](https://openaq.org/)'s archive for the gaps. All three are combined
in one view, `readings_all`, with one value per station-day, and every analysis uses PM2.5, because the official AQI stops in
2020. Daily Delhi weather comes from the
[Open-Meteo archive](https://open-meteo.com/en/docs/historical-weather-api)
(ERA5 reanalysis: mixing height, wind, rain, temperature), and daily crop-fire
counts in Punjab and northern Haryana from
[NASA FIRMS](https://firms.modaps.eosdis.nasa.gov/) (VIIRS satellite,
stubble seasons 2015–2025).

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
| OpenAQ has **no Delhi data from November 2022 to February 2025**, is missing most of February 2022, and has only about 30% of station-days for mid-2020 to 2021 | CPCB's own daily records fill it; they match OpenAQ (PM2.5 r 0.96, median difference 1.1%) and are used for every day they cover from July 2020 ([pre-registered](analysis_plans/cpcb_gap_preregistration.md); the 2020–21 download matches the official data at r 0.998). A stand-in monitor tried first failed its test ([plan](analysis_plans/backfill_preregistration.md)) |
| The weather record has **no mixing height for January–June 2024** (ERA5 on Open-Meteo, and four other models checked) | 2023–24's weather adjustment covers November–December only, and alert days without a forecast are left out, both written down before the affected results were computed |

## The queries

| # | Question | Technique |
|---|---|---|
| 01 | What's each station's 7- and 30-day trend? | `AVG() OVER (ROWS BETWEEN …)` |
| 02 | Which stations are worst each month? *(API only)* | `RANK()` vs `DENSE_RANK()` |
| 03 | Is this month better than a year ago, for the same stations? | Self-join on station + year − 1, gap check |
| 04 | How often is the city Very Poor or Severe, by season? | Station-days rolled up to city-days |
| 05 | What share of each station's days fall in each PM2.5 category? | `CASE` buckets + window totals |
| 06 | How do stations rank over a fair, common window? | Layered CTEs, `ROW_NUMBER()` |
| 07 | What happens to PM2.5 around each year's actual Diwali? | `VALUES` CTE of dates, `julianday()` offsets |
| 08 | How complete is the record, per station and year? | Coverage audit |
| 09 | What did the 2020 lockdown remove, pollutant by pollutant? | Unpivot + difference-in-differences |
| 10 | Is each pollutant regional or local? | Median via `ROW_NUMBER()` / `COUNT() OVER` |
| 11 | How often does PM2.5 break India's and WHO's limits? | City-day threshold counts |
| 12 | Why is winter worst? | Pollution joined to weather by month |
| 13 | Which weeks are dirtier than their weather explains? | Same-weather baseline from `CASE` buckets |
| 14 | Was the lockdown's weather unusual? | Windowed weather comparison |
| 15 | The lockdown effect, adjusted for weather | Weather-matched expected values |
| 16 | Which stations are *consistently* among the worst? | Monthly `RANK()` with eligibility rules |
| 17 | Which rule should trigger a "bad air tomorrow" alert? | `LEAD()` next-day pairs, precision / recall / first-bad-day recall, train/test split |
| 18 | Does crop-fire smoke from Punjab reach Delhi? | Satellite fire counts × wind direction, `NTILE()` thirds, Diwali weeks excluded |
| 19 | Is Delhi's winter air better than before 2020? | Two sources unioned, fixed 12-station panel, weather-adjusted ratio |
| 20 | Did burning fall, and did the smoke window clear? | Fire counts next to weather-adjusted smoke-window PM2.5, by year |
| 21 | How did each station change, 2018–19 to 2025–26? | Equal 12-month windows, coverage rule, CPCB first with OpenAQ filling missing station-days |
| 22 | What's the long-run monthly trend, 2015–2026? | Station-month roll-up across three sources, coverage flagged |
| 23 | Each station's 7- and 30-day rolling PM2.5, 2015–2026 | **Calendar** windows (`RANGE` over `julianday`) with minimum readings, weekly sampling |
| 24 | Does the alert rule still work on years it never saw? | Rules translated to PM2.5, scored on two unseen periods against pre-registered criteria |
| 25 | Is winter air better than before 2020, over eight winters? | Three sources, one per day; 19's panel picked from 19's own data; weather-adjusted ratio per winter |
| 26 | Does the alert rule work in the gap years? | 24's rules on CPCB data for Nov 2022 – Jan 2025, days without a weather forecast excluded |
| 27 | Did crop burning move out of the satellite's view? | Day vs night detections per season, pre-registered verdict computed in SQL |
| 28 | Each station's PM2.5, year by year (the map's time slider) | Station-year means with a coverage rule; part years and the incomplete current year flagged |
| 29 | Is winter smog Delhi's problem, or the whole northern plain's? | 19 cities on common days only, steady-station panels, pre-registered |
| 30 | How much of the plain's extra pollution is the weather? | Same-weather buckets across cities, geometric means |
| 31 | Are Delhi's bad days bad elsewhere too? | 15-day calendar-window anomalies, correlation written out in SQL |
| 32 | Does the stubble-season excess show up across the plain? | Query 13's baseline, city by city |

## The site

**[aqi-sql.onrender.com](https://aqi-sql.onrender.com/)**. It's on Render's
free tier, which puts the server to sleep after 15 minutes without a visit, so
the first visit after a quiet spell can take up to a minute to open.

Six pages, each doing one job:

- **Home** (`/`): the question, *is India's bad air the place, or the people?*, and the three answers so far, each linking to its chapter.
- **Latest readings** (`/now`): built for the public, answer first. Opens on **your own area**: it asks for your location, then shows the nearest monitor within 25 km and its distance, its 24-hour average, what that means for health, and other monitors nearby. Without a location it shows Delhi and says how to turn it on. A city search covers 218 towns; a city shows its middle monitor. A weather card gives the same 24 hours' wind and mixing height from the map's weather model, and whether they tend to trap or clear pollution (conditions, not a cause). Further than 25 km from any monitor, it gives the CAMS model's figure, marked as an estimate and without health advice, because the model can read far too low. The location is used only in the browser and never sent to the server; these readings come from the India map's file, rebuilt every 4 hours. **For Delhi:** the live **24-hour average** PM2.5 (the basis of CPCB's AQI) as one number and category, how many times India's and WHO's limits that is, how long the worst station has been above the Severe line ("14 hours in a row"), a **"bad air tomorrow?" alert** (the analysis's alert rule run on today's data and Open-Meteo's forecast, with its track record shown), what it means for health and what to do, and recent headlines from Google News. **"See the data behind it"** opens the rest: the latest and worst hour, an hour-by-hour line, every station's hours in a row above Severe and Very Poor, six pollutant tiles, a station map, and the most and least polluted stations. Data via OpenAQ, since CPCB's own live feed has been unreachable since October 2026. The server keeps the readings in memory for 30 minutes and refreshes them in the background. If it has just started and is still fetching, the page shows the last recorded readings with their time, then swaps in the live ones. A GitHub Action (`record_live.py`, every 4 hours, started by cron-job.org because GitHub's own schedule proved unreliable) saves the hourly readings, the alert's call and the forecast behind it to the [`live-data` branch](https://github.com/vanshajvr/aqi-sql/tree/live-data/data/live), for later analysis.
- **Map** (`/map`): PM2.5 over India in 3-hour steps, two days back and two ahead, with a play button and moving wind. The background is a model's estimate (CAMS) and the dots are the official monitors, on one colour scale, so places where the two disagree stand out. A second layer shows "the lid", the mixing height. Click a monitor to see its readings against the model; a side panel compares the two for 19 cities. The data is rebuilt by the same GitHub Action and read straight from the [`map-data` branch](https://github.com/vanshajvr/aqi-sql/tree/map-data), so the server does no extra work. Each run also saves every monitor's readings next to the model's to the `live-data` branch, so the gap between them can be analysed over a whole winter.
- **Findings** (`/findings`): the analysis as short chapters behind an India | Delhi switch, one at a time, each with its own link (`/findings#lid`) and a "How we know" note under every chart. India: *Place or people?* (the next test, in progress) and *The northern plain*. Delhi: *The lid* (winter smog is mostly the weather), *Stubble smoke*, *The lockdown test*, *Diwali*, *Then vs now* (eight winters, no clear trend yet) and *An early warning* (which alert rule to ship, as a cost vs value trade-off, and how it did on years it had never seen).
- **Explore** (`/explore`): the tools for digging in yourself. A **station map** with six views (PM2.5 2018–19 and 2025–26, change, NO2 hotspots, persistence, and **year by year**: a time slider with a play button that steps through 2015–2026, so you can watch the network grow and each winter's levels change) and a full profile for any station; **rankings** (the sortable station table and persistent hotspots); **compare two** stations side by side; rolling averages; days per category; and data coverage.
- **Method** (`/method`): sources, the SQL, how sure each number is (intervals and the tests written down in advance), how comparisons were kept fair and what was cleaned out, and a **download of the cleaned data**: every station-day 2015–2026 with six pollutants, city-wide days with weather, the station list and coverage, as CSVs in a zip with a README of columns, sources and their terms, and known gaps.

Across every page:

- **Light and dark themes**, with a toggle in the header (follows the system setting until you choose). Charts and maps recolour with it.
- **On phones**, a tab bar along the bottom (Home, Latest, Map, Findings, Explore) and a chapter row on Findings that swipes sideways.
- **Install it as an app**: on Android, Windows, Mac and ChromeOS the header shows an install button (Chrome or Edge); on iPhone and iPad it explains Safari's *Add to Home Screen*. It opens full-screen with its own icon, and shows the last readings it saw when offline (`static/manifest.webmanifest`, `static/sw.js`).

## Run it yourself

```bash
pip install -r requirements.txt -r api/requirements.txt   # add -r tests/requirements.txt for the tests

# 1. Build the database from the committed Delhi data (same as the Docker build)
mkdir -p data/raw && cp data/seed/*.csv data/raw/
python3 fetch_data.py         # clean + load into data/aqi.db
python3 build_dashboard.py    # writes the pages to site/
python3 build_download.py     # the cleaned-data zip served at /download/ (optional locally)

# 2. Serve the pages and the API (the maps and live readings need it): http://localhost:8000
python3 -m uvicorn api.main:app --reload --port 8000

# Optional
python3 fetch_weather.py      # weather up to today, incremental (saved days are kept as they are)
python3 fetch_fires.py        # crop fires, incremental (needs FIRMS_MAP_KEY; already in data/seed/)
python3 fetch_openaq.py       # raw 2020-26 station data (needs OPENAQ_API_KEY; ~15 min)
python3 fetch_openaq.py --since 2026-10-01   # top up recent days only (~4 min), then prepare_openaq.py
python3 prepare_openaq.py     # units + stitching -> data/seed/openaq_daily.csv (already committed)
python3 prepare_cpcb.py       # CPCB 2020-21 + 2022-26 daily files -> data/seed/cpcb_daily.csv (already committed)
python3 validate_backfill.py  # the pre-registered tests -> results/
python3 record_live.py        # save the last 7 days of hourly readings + today's alert call -> data/live/ (needs OPENAQ_API_KEY; ~4 min)
python3 build_map_data.py     # the India Map's data -> data/map/ (needs OPENAQ_API_KEY; ~12 min). The page reads the map-data branch, not this copy
python3 export_bi.py          # tidy CSVs for Tableau / Power BI, see exports/README.md
python3 india_coverage.py     # which Indian cities have enough data (needs OPENAQ_API_KEY and the full Kaggle files in data/raw/kaggle_india/; ~15 min)
python3 fetch_india.py        # 19 cities' PM2.5 and weather -> data/seed/india_*.csv (already committed)
python3 india_winter.py       # the pre-registered India test -> results/
python3 india_posthoc.py      # its post hoc checks -> results/
python3 uncertainty.py        # 95% intervals -> results/ (~15 min, fixed seed)
pytest tests/                 # the test suite
```

`data/seed/` holds everything the build needs: the Delhi subset of the Kaggle
data, the CPCB and OpenAQ daily records from 2020, station coordinates,
weather, crop fires and the US Embassy series. To start from the full Kaggle
download instead, put its `stations.csv` and `station_day.csv` in `data/raw/`,
and run `geocode_stations.py` to rebuild the coordinates.

## Project layout

```
aqi-sql/
├── FINDINGS.md           the write-up
├── queries/              32 SQL files, one question each
├── analysis_plans/       pre-registered tests, committed before the results
├── fetch_data.py         load + clean (sensor-fault rules live here)
├── fetch_weather.py      Open-Meteo weather download (incremental)
├── fetch_fires.py        NASA FIRMS crop-fire download (incremental)
├── fetch_openaq.py       OpenAQ download (stations + US Embassy)
├── prepare_openaq.py     OpenAQ unit rules + sensor stitching
├── prepare_cpcb.py       CPCB 2020-26 daily data: station mapping + value checks
├── validate_backfill.py  runs the pre-registered backfill tests
├── record_live.py        permanent log of live readings and alert calls (run by .github/workflows/record-live.yaml)
├── build_map_data.py     the India Map's data: model grid, wind, monitors (same workflow)
├── geocode_stations.py   station coordinates (only needed when starting from the full Kaggle download)
├── capture_live_fixture.py  test fixture from CPCB's old live API (optional)
├── aqi.py                CPCB AQI from concentrations
├── build_dashboard.py    renders the site pages (templates/) from the queries
├── build_download.py     the public cleaned-data zip (CSVs + README)
├── export_bi.py          CSVs for Tableau / Power BI
├── india_coverage.py     which Indian cities and winters have enough data
├── fetch_india.py        PM2.5 and weather for 19 cities, cleaned by the plan's rules
├── india_winter.py       the pre-registered India test, with intervals
├── india_posthoc.py      checks made after seeing its result
├── uncertainty.py        bootstrap / Wilson intervals → results/
├── results/              confidence intervals, backfill validation (pass and fail)
├── dashboard/            chart builders (Plotly), the station table
├── templates/            base.html (header, footer, tab bar) + pages/, one file per page
├── static/               site.css (layout, themes), site.js (starts each page), the maps, the Latest readings board, near_you.js (readings for any place), fx.js (card movement)
├── api/                  FastAPI service + Dockerfile (latest.py: live readings; tomorrow.py: the alert; news.py: headlines; assets.py: file versions, so a deploy never mixes old and new)
├── data/seed/            committed Delhi data, OpenAQ and CPCB backfills, weather, fires (Docker build input)
├── tests/                query, API, cleaning and live-parsing tests
├── exports/README.md     BI data dictionary
└── .github/workflows/    CI (tests + Docker build) and the scheduled live-data and India Map job
```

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

## Future scope

### Watching the trend

- **Re-run "then vs now" each winter.** Eight winters can't yet separate a
  small improvement from none. The pipeline is incremental, so each new
  winter is a short download plus a re-run.
- **Score the alert on real forecasts.** It was tested with the next day's
  actual weather, a perfect forecast. From November 2026 the `live-data`
  branch logs each day's call and the forecast it used, so after a
  winter its real hit rate and false-alarm rate can be measured.
- **Fill 2024's missing mixing height** from a second reanalysis (e.g. NASA's
  MERRA-2), so 2023–24 can be weather-adjusted over the whole winter.
- **See the evening fires.** The night-pass test supports burning moving away
  from the afternoon overpass, but neither VIIRS pass sees fires lit in the
  evening and out by 01:30. Geostationary satellites (e.g. INSAT-3D) image
  every 15–30 minutes and could measure how much burning is now hidden.

### Beyond Delhi: pollution across India

- **Confirm or overturn the India result next winter.** The plain-versus-rest
  test found no clear divide, and its plan names winter 2026–27 as the
  confirmation: one re-run after February 2027.
- **Why did the plain's monitors drop 45% when Delhi's didn't?** From
  December 2026 every monitor's 3-hour readings are saved next to the CAMS
  model's (`live-data` branch, `model_vs_monitors/`), so the gap can be
  tracked city by city through the winter; satellite haze readings
  (e.g. MODIS aerosol depth) would be an independent third witness.
- **Did the National Clean Air Programme work?** NCAP set pollution targets
  for about 130 cities in 2019. Comparing those cities with the rest, after
  allowing for weather, is the same difference-in-differences method as the
  lockdown test, applied to a national policy.
- **How far does the Punjab smoke travel?** The fire-and-wind test, run city
  by city downwind.
- **How much do temperature and pollution move together?** The Delhi
  analysis measured the mixing height, not temperature, and the India test
  couldn't say how much of the gap between cities the weather explains (its
  plan's conditions weren't met). A pre-registered test could ask whether
  colder days and colder cities carry more PM2.5 once mixing height, wind and
  rain are allowed for, or whether temperature only matters through the
  mixing height.

### Smaller ideas

- **Re-score past winters with archived forecasts.** Open-Meteo keeps old
  forecast runs (from about 2022), so the recent winters' alert tests could
  be repeated with the forecast that was actually available, without waiting
  for the live log.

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
