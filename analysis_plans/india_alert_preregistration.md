# A "bad air tomorrow" alert for India (pre-registered)

Written 26 December 2026, before any alert rule was scored on any city outside
Delhi. The four choices in "Decisions" were agreed with the project owner first.
Results will be reported against these exact rules, pass or fail.

## The question

Delhi's alert (rule E: today's PM2.5 above 90, and tomorrow a low lid below
550 m with under 1 mm of rain) was built and tested on Delhi. Can a rule like it
warn other Indian cities a day before their air turns bad?

## Decisions

1. **A bad day is a city-day with PM2.5 above 120 µg/m³**, CPCB's "Very Poor"
   line, as in Delhi's alert.
2. **Two regions, judged separately.** The northern plain is every city in
   Punjab, Haryana, Chandigarh, Uttar Pradesh and Bihar. The rest of India is
   everywhere else. Delhi keeps rule E unchanged and is not part of this test.
   A region's alert goes live only if it passes.
3. **Towns that weren't tested**, in a region that passed, get the alert with the
   words "not tested in your town".
4. **If neither region passes**, there is no India alert, and the failure is
   published on the site and in FINDINGS.md.

## Data

| | Tuning | Test |
|---|---|---|
| **Period** | 2015 – 24 March 2020 | 1 March 2025 – 30 September 2026 |
| **PM2.5** | Kaggle (CPCB stations) | `data/seed/india_pm25_daily.csv` (OpenAQ, cleaned by the India winter plan) |
| **Cities** | Every Kaggle city outside Delhi | The 18 cities of the India winter plan, Delhi excluded |
| **City-day** | Mean of reporting stations, at least 1 | Mean of reporting stations, at least 2 (the India plan's rule) |
| **Weather** | ERA5 via Open-Meteo at each city centre, fetched for this plan | `data/seed/india_weather_daily.csv` (ERA5, same source) |

The tuning period needs only 1 station a city-day because the Kaggle years have
few. The forecast is the actual next-day weather (a perfect forecast), as in
every Delhi test, so live alerts will miss more than these scores say.

**What has been seen already.** The test period's PM2.5 and weather were used in
the India winter comparison (city winter medians and its post hoc checks). No
alert rule has been scored on them, and no onsets have been counted. Winter
2026–27 is not used: it stays closed until 28 February 2027 under the other two
plans.

## Rules

An onset ("first bad day") is a bad day after a day that wasn't, on consecutive
calendar days, as in query 17.

**Tuned rule, one per region.** Alert when today's PM2.5 > *T* and tomorrow's
mixing height < *H* and tomorrow's rain < 1 mm, with *T* in {60, 75, 90, 105}
µg/m³ and *H* in {450, 550, 700, 850, 1000} m. On the tuning data, pick the
pair with the highest onset recall among those with at most 4 false alerts per
30 city-days. Ties go to fewer false alerts, then to the lower *H*.

**The chosen *T* and *H* are written into this file and committed before the test
data is scored.** That is the second lock.

**Compared against, on the test data:**
- **A, calendar:** alert every day from November to January.
- **C, pollution building:** alert when today's PM2.5 > 90. (Delhi's plan used
  "today > 120" as its comparison, but that can never warn before a first bad
  day, so it proves nothing.)
- **E, Delhi's rule unchanged**, reported only. It can't make a region pass.

## Pass mark, for each region

All four must hold for the region's tuned rule on the test data:

| Check | Pass if |
|---|---|
| Enough to judge | At least 20 onsets in the region |
| First bad days warned | At least 50% |
| False alerts | At most 4 per 30 city-days |
| Against the simple guesses | More onsets warned than both A and C |

Onset recall is also reported with a Wilson 95% interval, and per city.
Scores are pooled over the region's city-days.

## What goes live

- **A region that passes:** its rule runs on Latest readings for any place in it.
  It uses the place's 24-hour PM2.5 and Open-Meteo's forecast for that spot. Tested
  cities show the result; other towns get "not tested in your town". The page
  states that a real forecast does worse than the perfect one the test used.
  This needs tomorrow's rain added to what the live recorder saves.
- **A region that fails:** no alert, and a line saying it was tested and failed.
- **Delhi:** unchanged.
- **Confirmation:** both regions' rules are scored once more on winter 2026–27
  after 28 February 2027, with the same pass mark, and the site reports that too.
