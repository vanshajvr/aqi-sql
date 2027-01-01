# The site

A tour of [aqi-sql.onrender.com](https://aqi-sql.onrender.com/): what each page shows, and where its data comes from.

[← Back to the README](../README.md) · [Method](METHOD.md) · [Running it](RUNNING.md) · [Future scope](ROADMAP.md)

**On this page:** [Home](#home) · [Latest readings](#latest-readings) · [Map](#map) · [Findings](#findings) · [Explore](#explore) · [Method](#method) · [On every page](#on-every-page) · [Hosting](#hosting)

| Page | Address | In one line |
|---|---|---|
| Home | `/` | The project's question, and the three answers so far |
| Latest readings | `/now` | The air where you are now, and whether tomorrow looks bad |
| Map | `/map` | PM2.5 over India, two days back and two ahead |
| Findings | `/findings` | The analysis, as short chapters |
| Explore | `/explore` | Station maps, rankings and comparisons to dig into yourself |
| Method | `/method` | Sources, the SQL, how sure each number is, and the data download |

## Home

The question, *is India's bad air the place, or the people?*, and the three
answers so far. Each answer links to its chapter in Findings.

## Latest readings

Built for the public: the answer comes first, the detail after.

**Your area**

- It asks for your location, then shows the nearest monitor within 25 km: its
  distance, its 24-hour average, and what that means for health. Other
  monitors nearby are listed below it.
- Without a location, it shows Delhi and explains how to turn location on.
- A city search covers 218 towns. A city shows its middle monitor.
- A weather card gives the same 24 hours' wind and mixing height, and whether
  they tend to trap or clear pollution (conditions, not a cause).
- More than 25 km from any monitor, it shows the CAMS model's figure instead,
  marked as an estimate and without health advice, because the model can
  read far too low.
- Your location stays in the browser and is never sent to the server.
  These readings come from the India map's file, rebuilt every 4 hours.

**Delhi**

- The live **24-hour average** PM2.5 (the basis of CPCB's AQI), as one number
  and a category, and how many times India's and WHO's limits that is.
- How long the worst station has been above the Severe line ("14 hours in a row").
- A **"bad air tomorrow?" alert**: the analysis's alert rule, run on today's
  data and Open-Meteo's forecast, with its track record. If the readings are
  more than 24 hours old (OpenAQ running late), it pauses instead of guessing.
- What it means for health, what to do, and recent headlines from Google News.

**"See the data behind it"** opens the rest: the latest and worst hour, an
hour-by-hour line, each station's hours in a row above Severe and Very Poor,
six pollutant tiles, a station map, and the most and least polluted stations.

**Where the data comes from**

- Readings come from OpenAQ, because CPCB's own live feed has been unreachable
  since October 2026.
- The server keeps them in memory for 30 minutes and refreshes them in the
  background. Just after a restart, the page shows the last recorded readings
  with their time, then swaps in the live ones.
- A GitHub Action (`record_live.py`, every 4 hours, started by cron-job.org
  because GitHub's own schedule proved unreliable) saves the hourly readings,
  the alert's call and the forecast behind it to the
  [`live-data` branch](https://github.com/vanshajvr/aqi-sql/tree/live-data/data/live),
  for later analysis.

## Map

- PM2.5 over India in 3-hour steps, two days back and two ahead, with a play
  button and moving wind.
- The background is a model's estimate (CAMS); the dots are the official
  monitors. Both use one colour scale, so places where they disagree stand out.
- A second layer shows "the lid", the mixing height.
- Click a monitor to see its readings against the model. A side panel
  compares the two for 19 cities.

**Where the data comes from:** the same GitHub Action rebuilds it, and the page
reads it straight from the [`map-data` branch](https://github.com/vanshajvr/aqi-sql/tree/map-data),
so the server does no extra work. Each run also saves every monitor's readings
next to the model's to the `live-data` branch, so the gap between them can be
analysed over a whole winter.

## Findings

The analysis as short chapters behind an **India | Delhi** switch, one at a
time. Each chapter has its own link (for example `/findings#lid`) and a
"How we know" note under every chart.

| India | Delhi |
|---|---|
| *Place or people?* (the next test, in progress) | *The lid*: winter smog is mostly the weather |
| *The northern plain* | *Stubble smoke* |
| | *The lockdown test* |
| | *Diwali* |
| | *Then vs now*: eight winters, no clear trend yet |
| | *An early warning*: which alert rule to ship, and how it did on years it had never seen |

## Explore

Tools for digging in yourself:

- **Station map** with six views: PM2.5 2018–19 and 2025–26, change, NO2
  hotspots, persistence, and **year by year** (a time slider with a play
  button through 2015–2026, so you can watch the network grow and each
  winter's levels change). Click a station for its full profile.
- **Rankings**: the sortable station table, and persistent hotspots.
- **Compare two** stations side by side.
- Rolling averages, days per category, and data coverage.

## Method

- Sources and the SQL.
- How sure each number is: intervals, and the tests written down in advance.
- How comparisons were kept fair, and what was cleaned out.
- A **download of the cleaned data**: every station-day 2015–2026 with six
  pollutants, city-wide days with weather, the station list and coverage, as
  CSVs in a zip, with a README of columns, sources, their terms and known gaps.

## On every page

- **Light and dark themes**, with a toggle in the header. It follows the
  system setting until you choose. Charts and maps recolour with it.
- **On phones**, a tab bar along the bottom (Home, Latest, Map, Findings,
  Explore), and a chapter row on Findings that swipes sideways.
- **Install it as an app.** On Android, Windows, Mac and ChromeOS the header
  shows an install button (Chrome or Edge); on iPhone and iPad it explains
  Safari's *Add to Home Screen*. It opens full-screen with its own icon, and
  shows the last readings it saw when offline (`static/manifest.webmanifest`,
  `static/sw.js`).

## Hosting

The site runs on Render's free plan, which puts the server to sleep after
15 minutes without a visit. The first visit after a quiet spell can take up
to a minute to open.
