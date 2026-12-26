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

## Amendment, 26 December 2026, before tuning was run

The tie rule left one case open: two thresholds *T* that tie on onset recall,
false alerts and *H*. The higher *T* wins, as the stricter rule.

## Amendment, 26 December 2026, after tuning and before the test data was scored

**Found in tuning:** the plain's chosen rule is "today > 90" with two more
conditions, so it can never warn before more onsets than rule C ("today > 90")
alone. The comparison as written made the plain fail before it was tested. In
tuning, C warned more (72% against 64%) but with 4.3 false alerts per 30
city-days, over the limit.

**Change, agreed with the project owner:** a region's rule must warn before more
onsets than each of A and C **that stays within 4 false alerts per 30 city-days
on the test data**. A simple guess over that limit is one we wouldn't ship either,
so it isn't a bar to beat. Everything else is unchanged, including the limit of 4.

If the test fails, the failure is reported as written here. Any later change to
the limit, or a new rule, would be tuned again and need new data to test it.

## Chosen thresholds (from tuning, `results/india_alert_tuning.csv`)

- **Plain:** T = 90 µg/m³, H = 1000 m. In tuning (5 cities, 313 onsets): 64% of
  onsets warned, 3.2 false alerts per 30 city-days.
- **Rest:** T = 75 µg/m³, H = 1000 m. In tuning (20 cities, 265 onsets): 69% of
  onsets warned, 3.7 false alerts per 30 city-days.

Both chose the loosest *H* in the grid: outside Delhi, the low lid adds little to
"polluted today, dry tomorrow". This is reported with the result either way.

## Result, 26 December 2026 (run once, after the thresholds were committed)

Test data: 1 March 2025 – 30 September 2026 (`results/india_alert_test.csv`).

| Region | Verdict | Onsets | Warned | False alerts / 30 city-days |
|---|---|---|---|---|
| **Plain** (6 cities) | **Not enough to judge** | 9 (20 needed) | 6 (67%) | 0.7 |
| **Rest** (12 cities) | **PASS** | 31 | 18 (58%, 95% interval 41–74%) | 1.9 |

**Rest of India passes, narrowly.** It warned before 18 first bad days against 17
for C ("today > 90", within the limit at 0.9 false alerts), so it won by one day.
A (calendar) was over the limit at 4.4 and didn't count. Delhi's rule E warned 14.
The passes came mostly from Guwahati (5 of 5), Kolkata (5 of 5) and Jaipur
(3 of 3). Thiruvananthapuram (0 of 5) and Chennai (1 of 5) were missed almost
entirely, so the coastal south is the weak part.

**The plain can't be judged.** Its monitors logged only 9 first bad days in 19
months. That fits the India winter plan's finding that the plain's monitors now
read far lower than before and than the CAMS model. So it says as much about the
monitors as about the air. By decision 2, the plain gets no alert for now; winter
2026–27 is its next chance (after 28 February 2027).
