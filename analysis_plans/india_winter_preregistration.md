# Is winter smog Delhi's problem, or the whole northern plain's?

Written **2026-12-15, before any PM2.5 value from a city other than Delhi was
loaded, averaged or plotted in this project.** Results will be reported against
these exact criteria in `results/`, whichever way they fall.

## Why ask

The Delhi analysis found that winter smog is mostly the weather, and that PM2.5
is regional within the city. Both suggest the problem doesn't stop at Delhi's
border, but data from one city can't show that. If the whole plain is as bad,
a Delhi-only plan can't fix Delhi's winter.

## What has been looked at already

- **Coverage only**, from `india_coverage.py`: how many stations reported, on
  which days, and for how many hours (`results/india_coverage.csv`).
- **Weather**, with no PM2.5 beside it: mixing height, wind and rain for 19
  cities, March 2025 – November 2026. It was used to check that plain and
  non-plain cities share enough similar winter days to compare (they do: over
  80% of dry winter city-days fall in a weather bucket both groups have).
- **Delhi's own PM2.5**, which the whole project is about, including 2025–26.
- **General knowledge.** Plain cities are widely reported to be heavily
  polluted, and a published map of one hour (4 November 2019) showed a band
  across the plain. So "the plain is polluted too" would surprise nobody. What
  isn't known is how close those cities come to Delhi over a whole winter, and
  how much of the gap to the rest of India the weather explains. The thresholds
  below are set on those two questions.

## Cities

Fixed in advance. Each has at least 2 stations reporting on most days of winter
2025–26.

| Group | Cities |
|---|---|
| **Delhi** | Delhi |
| **Plain** (6) | Chandigarh, Agra, Kanpur, Lucknow, Varanasi, Patna |
| **Rest** (10) | Jaipur, Ahmedabad, Bhopal, Nagpur, Mumbai, Pune, Hyderabad, Bengaluru, Chennai, Thiruvananthapuram |
| **East** (2) | Kolkata, Guwahati |

- **East is kept out of the main test.** Kolkata is on the lower Ganges plain
  and Guwahati is in the Brahmaputra valley, so neither belongs clearly in
  either group. Both are shown, and Kolkata is moved into "Plain" in a
  sensitivity run.
- **Jaipur borders the plain** but counts as "Rest". That makes a plain–rest
  divide harder to find, not easier.
- **Amritsar and Visakhapatnam are left out**: one station each.
- Delhi's satellite cities (Noida, Gurugram, Ghaziabad, Faridabad) are left
  out. They're part of the same urban area, so they'd answer the wrong
  question.

## Data

- **Main winter:** 1 November 2025 – 28 February 2026, all cities from OpenAQ,
  Delhi included, so every city has the same source.
- **Station-day:** OpenAQ's daily mean, with at least 16 of 24 hours (counted
  as in `india_coverage.py`).
- **Panel:** stations with a usable value on at least 75% of the days their
  city has any data that winter. Entries for the same monitor are merged.
- **City-day:** the mean of the panel's stations, with at least 2 reporting.
- **Common days:** only days when at least 15 of the 19 cities have a city-day.
  About 17 days that winter are blank nationwide, mostly in January and
  February, and this keeps every city on the same calendar.
- A city with a city-day on under 60% of the common days is dropped and named.

**Cleaning (fixed now, since the values are unseen):**

- Drop values ≤ 0 or above 999 µg/m³.
- Drop a station's run of 3 or more consecutive days with the same value to one
  decimal place (a stuck sensor).
- In cities with at least 3 panel stations, drop a station whose winter median
  is more than 3 times, or less than a third of, the median of the city's other
  stations. Each one is listed in the results.

## 1. Primary test: how far does Delhi's winter reach?

For each city, take its mean PM2.5 over the common days. Then:

- **Reach** = median of the 6 plain cities ÷ Delhi
- **Divide** = median of the 6 plain cities ÷ median of the 10 other cities

**Verdict**, read from the top; the first match applies:

| Condition | Verdict |
|---|---|
| Lower end of the Divide's 95% interval ≤ 1.25 | **No clear plain–rest divide** |
| Reach ≥ 0.70 | **The whole plain's problem** |
| Reach ≤ 0.50 | **Mainly Delhi's problem** |
| Reach between 0.50 and 0.70 | **Shared, but clearly worst in Delhi** |

If Reach's 95% interval crosses into another band, the verdict is reported as
**"not settled"**, with the leaning named.

**Intervals:** bootstrap, 2,000 replicates, seed 42. Each replicate resamples
calendar weeks (the same weeks for every city, because weather is shared) and
stations within each city.

**Why these numbers:** 0.70 and 0.50 are judgement calls: "within about a third
of Delhi" and "half of Delhi or less". The verdict is also shown with 0.60 and
0.80 in place of 0.70. Only 0.70 counts.

**Sensitivity runs**, reported beside the result and not able to change it:

1. Kolkata moved into "Plain"
2. Delhi from CPCB's own data instead of OpenAQ
3. Each plain city left out in turn
4. Means instead of medians across cities

## 2. Secondary: is it the lid?

How much of the gap between the plain and the rest is winter weather?

- Dry city-days (rain under 1 mm) in the main winter, for the 6 plain and 10
  other cities, sorted into the Delhi analysis's buckets: mixing height (under
  250, 350, 450, 600, 800 m, and above) by mean wind speed (under 5, 8, 12 km/h,
  and above). Weather is Open-Meteo's ERA5 at each city's centre.
- A bucket counts if each group has at least 10 city-days in it, from at least 2
  cities.
- **Raw gap:** ratio of geometric mean PM2.5, plain ÷ rest, over all days in the
  buckets that count.
- **Same-weather gap:** the same ratio within each bucket, averaged on the log
  scale and weighted by the plain's number of days.
- **Weather's share** = 1 − ln(same-weather gap) ÷ ln(raw gap).

| Weather's share | Reading |
|---|---|
| 50% or more | Mostly the lid |
| 20% to 50% | Partly the lid |
| Under 20% | Mostly not the lid: emissions, terrain or drifting pollution |

Not computed if the buckets that count hold under 50% of the plain's dry days,
or if the raw gap is under 1.25 (too small to divide up). The interval uses the
same bootstrap.

**Limits, stated now:** this is a comparison between different cities, not an
experiment. It can't separate local emissions from pollution blown in, and
weather inside one bucket can still differ between north and south.

## 3. Secondary: do the cities go up and down together?

- For each city, take ln(PM2.5) minus its own centred 15-day average (at least 8
  days present). This removes the season, so cities can't match just because
  winter is worse everywhere.
- Correlate each city with Delhi over the main winter.
- **"The plain moves as one"** if the plain's median correlation is at least
  0.40 and the 95% interval for plain minus rest is wholly above 0.
- Shown against distance from Delhi, since nearer cities should match better
  whatever the cause.

## 4. Descriptive (no pass or fail)

- Share of common days above 60 µg/m³ (India's 24-hour limit), 120 (Very Poor)
  and 250 (Severe), per city.
- The late-October to mid-November excess over each city's own same-weather
  baseline (query 13's method, March 2025 – September 2026), from west to east.
  Diwali falls in the same weeks nationwide, so this can't isolate crop smoke.

## 5. Does it hold in another winter?

**Winter 2026–27 is the real confirmation.** It's under way, every city is
reporting, and none of it has been looked at outside Delhi. Sections 1–3 will be
re-run unchanged on **1 November 2026 – 28 February 2027**, once, after
28 February 2027. The finding is "confirmed" only if section 1 gives the same
verdict. Live maps or dashboards built before then may show these cities'
readings; the rules above stay fixed regardless.

**Winter 2019–20 is supporting evidence only.** On Kaggle's data, just one plain
city besides Delhi (Lucknow) has 2 stations for the full winter; Patna has them
for January and February 2020. Their ratios to Delhi will be reported, with no
verdict.

## What this can't show

- **Trends.** No city has usable data for winters 2022–23 to 2024–25 on OpenAQ,
  so nothing here says whether any city is improving.
- **The National Clean Air Programme's effect**, for the same reason.
- **Rural air.** Every station is in a city.
- **Exact city averages.** Delhi has about 28 steady stations, some cities 2 to
  4, and where they stand matters. The station bootstrap covers part of that
  uncertainty, not all of it.

## Changes

Any change after this file is committed goes in a dated amendment below, saying
what had been seen by then.

### Amendment 1: results, and post hoc checks

Made **2026-12-15, after running sections 1–4 as written.** The rules, the
verdict and the 2026–27 confirmation are unchanged.

**Result of section 1:** Reach 0.35 (95% interval 0.31–0.40), Divide 1.04
(0.89–1.20), on 102 common days. Verdict: **no clear plain–rest divide**. It
holds in every sensitivity run and at both alternative thresholds. Section 2's
weather share isn't computed, because the raw gap (0.99) is under 1.25. Section
3: not shown. Full table: `results/india_winter_test.csv`.

**Details the plan left open**, settled in code:

- The 15-day averages in section 3 use the 7 days either side of the winter.
- In the bootstrap, which days count (2 stations, common days, weather buckets)
  is settled on the real data, not again in each replicate.
- For winter 2019–20, panels are set within each city's own window. Patna's
  extra stations opened in December 2019, so the full-winter panel left it with
  one station and no result. This was fixed after section 1's point estimates
  had been computed, but before any result was displayed.

**Why more checks were made.** The result contradicts the 2019–20 supporting
evidence, where Lucknow was at 0.82 of Delhi and Patna 0.75. Either the plain's
air improved very fast, or its monitors now read low. These checks
(`india_posthoc.py`) are **post hoc** and don't change the verdict:

- **Same stations, winter 2021–22 to 2025–26:** the median change was −45% at 21
  plain stations, all of which fell, against −13% at 23 Delhi stations and −1%
  at 35 in the rest.
- **The CAMS model**, which isn't built from these monitors' readings here, puts
  the plain cities at a median 0.93 of Delhi and 2.2 times the rest. It's coarse
  and has its own errors: it reads Delhi far too low, and it wouldn't see a
  recent cut in local emissions. But it's a different answer, not a small
  disagreement.
- **Others have found the same gap.** A November 2026 preprint
  ([Vaidya, EarthArXiv](https://doi.org/10.31223/x5sz53); abstract read, not
  peer reviewed as far as we know) reports station PM2.5 in Uttar Pradesh down
  47% between 2016–19 and 2023–24, against 19% in satellite estimates at the
  same places. It calls the cause unresolved.

**How the result should be worded:** "Official monitors show no plain–rest divide
in winter 2025–26, but in the plain cities they disagree sharply with
independent estimates, so this can't be read as the plain's air being as clean
as the rest of India's." The checks don't show why the readings are low.
Possible reasons include real local improvement, where monitors stand, and how
they're run or calibrated.

**The 2026–27 confirmation** uses the same monitors, so a repeat of the verdict
would confirm what the monitors say, not settle whether they're right.
