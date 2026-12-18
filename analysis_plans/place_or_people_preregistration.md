# Is India's bad air the place, or the people?

Written **18 December 2026, before any of the data in "Data" below was loaded,
averaged or plotted.** It counts as pre-registered from the commit that adds it.
Results will be reported against these exact criteria in `results/`, whichever
way they fall.

## Why ask

The Delhi analysis found that winter smog is mostly the weather, and the India
test found no clear divide between the plain and the rest of India by what the
monitors say. Neither says what a city could do about its own air. That is the
question here: **how much of a city's winter PM2.5 comes with the place (its
weather and the air of the region around it), and how much does the city add
itself?**

"Place" doesn't mean natural. The region's air includes other people's
pollution: crop fires, neighbouring towns, power stations upwind. The split is
between what a city can't fix alone and what it adds on top. That is the
question a city's own clean-air plan depends on.

## What has been looked at already

- **Winter 2025–26 city averages** for the 19 cities in the India test
  (`results/india_winter_test.csv`): each city's mean PM2.5, and the plain and
  rest medians. That is why 2025–26 is only a pilot here (section 6).
- **Weather** for those 19 cities, March 2025 – November 2026, with no PM2.5
  beside it.
- **Delhi's own data**, all of it, including the lockdown.
- **Live displays.** The site's Latest readings page and India map show the
  current day's readings for many cities. A few days of winter 2026–27 have
  been seen that way, incidentally. The map's side panel showed monitor and
  model values for 19 cities on 17 December 2026. Nothing has been averaged,
  stored or compared.
- **The monitors' problem.** The India test's post hoc checks found that the
  plain's monitors fell 45% from winter 2021–22 to 2025–26 at the same
  stations, against 13% in Delhi and 1% elsewhere, and now read well below the
  CAMS model. Why is unresolved. This plan is built around that (section 4).
- **Station counts only** for the ring stations and the lockdown, from
  `ring_coverage.py` (`results/ring_coverage.csv`,
  `results/lockdown_coverage.csv`). OpenAQ sends values along with the counts;
  the script discards them without storing, printing or using them.
- **Values not looked at:** any station outside the 19 city centres (the "ring"
  stations below), any pollutant other than PM2.5 outside Delhi, any city's
  lockdown data outside Delhi, and the emissions inventory.

## The split

Everything is on the log scale, so factors multiply. For each city *c* over the
winter, with geometric means over days:

- **City** = the city's PM2.5
- **Ring** = the PM2.5 of the towns around it, 40–250 km away (below)
- **Weather** *W_c* = how much the city's weather raises or lowers PM2.5,
  compared with the average city's weather

Then a city's PM2.5, relative to the average city, splits exactly into three
factors:

| Factor | Meaning | Defined as |
|---|---|---|
| **Weather** | the lid: shallow, still, dry air | *W_c* |
| **Region** | the air the city sits in, at average weather | ln Ring − *W_c* |
| **The city's own** | what the city adds on top of its region | ln City − ln Ring |

Each is centred on the mean across cities, so they add up to the city's
difference from the average city. Shown on the site as three multipliers, for
example: "its weather makes it 1.4× worse than the average city; its region's
air is 1.6×; the city adds 1.3× on top".

**Place** = Weather + Region. **People** = the city's own.

The city's own factor is **what the city adds beyond a typical town nearby**, not
everything it emits. The ring towns have emissions too, and some of the city's
pollution drifts out to them, so it usually understates the city's full
contribution. It can also be below 1×, where a city is cleaner than its region.

## Cities

**18 of the India test's 19 cities**, checked by station counts on 18 December
2026:

| Group | Cities |
|---|---|
| **Delhi** | Delhi |
| **Plain** (6) | Chandigarh, Agra, Kanpur, Lucknow, Varanasi, Patna |
| **Rest** (9) | Jaipur, Ahmedabad, Bhopal, Nagpur, Mumbai, Pune, Hyderabad, Bengaluru, Chennai |
| **East** (2) | Kolkata, Guwahati |

**Thiruvananthapuram is left out**: its ring has 1 steady station in the pilot
winter and 2 so far in the main one, and the rule needs 3. In every other city
the ring rule holds on at least 88% of common days in both winters (the main
winter counted to 13 December). The thinnest rings are Guwahati (4 steady
stations so far), Chennai (6) and Lucknow (7). A city that falls below the 60%
rule by the end of the winter is dropped and named.

## Data

- **Main winter: 1 November 2026 – 28 February 2027**, all from OpenAQ, Delhi
  included, run once after 28 February 2027 (alongside the India test's
  re-run).
- **Pilot winter: 1 November 2025 – 28 February 2026** (section 6).
- **Station-day, panel, city-day, common days and cleaning:** exactly as in
  `india_winter_preregistration.md` (daily mean with 16 of 24 hours; stations
  present on 75% of their city's days; at least 2 stations per city-day; common
  days when at least 15 cities report; the same three cleaning rules).
- **Ring stations:** every OpenAQ PM2.5 station 40–250 km from the city centre,
  except those within 40 km of another study city's centre (so Kanpur doesn't
  count as Lucknow's background). Same panel and cleaning rules.
- **Ring-day:** the median of the ring stations, with at least 3 stations from
  at least 2 different towns. A city whose ring meets that on under 60% of the
  common days is dropped from sections 1–3 and named.
- **Ring panel:** stations present on 75% of the days their ring has any data.
- **Weather:** Open-Meteo ERA5 at each city centre: daily mean mixing height,
  mean 10 m wind speed, rain. Already fetched for the pilot winter; the main
  winter's is fetched with its PM2.5.

## 1. Primary: place or people?

Across the cities kept, with *T_c* = ln City (centred), *P_c* = Weather + Region
and *Z_c* = the city's own:

- **Place share** = cov(*P*, *T*) ÷ var(*T*)
- **People share** = cov(*Z*, *T*) ÷ var(*T*)

The two add up to 1 by construction. Together they say how much of the
difference between Indian cities' winter air goes with the place and how much
with what each city adds.

**Verdict**, by the place share:

| Place share | Verdict |
|---|---|
| 0.67 or more | **Mostly the place** |
| 0.33 to 0.67 | **Both** |
| 0.33 or less | **Mostly the people** |

If the 95% interval crosses a boundary, the verdict is **"not settled"**, with
the leaning named. 0.67 and 0.33 ("two thirds") are judgement calls; the verdict
is also shown at 0.60 / 0.40 and at 0.75 / 0.25. Only 0.67 / 0.33 counts.

**Within place**, the same decomposition gives the weather's and the region's
shares of *P*, reported with intervals and no verdict.

**Per city**, the three multipliers with intervals. For **Delhi**, the city's
own factor is reported as its own headline: "Delhi adds *x*× on top of its
region".

**Intervals:** bootstrap, 2,000 replicates, seed 42. Each replicate resamples
calendar weeks (the same weeks for every city and ring) and stations within each
city and within each ring. Cities aren't resampled, so the verdict is about
**these 18 cities**, not every Indian city.

**Known lean, stated now.** Errors in a city's own readings count as "the city's
own" by construction, so noisy monitors push the result towards "people".
Simulated with 15 made-up cities (no real data), a true place share of 0.80 came
out at a median of 0.70 when each city and ring average was off by about 15%,
and a true 0.50 came out at 0.44. So a "mostly the place" verdict is the safer
one to believe, and a narrow "mostly the people" will be reported with this
caveat.

## 2. The weather factor

A single model fitted on all city-days of the winter:

ln PM2.5 = city effect + mixing-height bin × wind bin + rain + error

- Bins as in the Delhi analysis: mixing height under 250, 350, 450, 600, 800 m
  and above; wind under 5, 8, 12 km/h and above. Rain: 1 mm or more, or not.
- *W_c* = the mean over the city's days of its fitted weather terms, centred
  across cities.
- The weather's effect is assumed to be the same multiplier in every city. As
  a check, the model is also fitted separately on the plain and on the rest.
  If *W* changes the verdict, that is reported.

The ring shares the city's weather, so the same *W_c* is taken off both. That
assumes the city's own factor doesn't depend on the weather, which is checked:
the correlation between daily ln(City ÷ Ring) and mixing height is reported per
city.

## 3. Fingerprints of the city's own share (indicative)

These point to sources; they don't measure them. No verdicts.

- **Pollutant increments**, City ÷ Ring, where at least 2 city and 2 ring
  stations report that pollutant on 60% of common days:
  - NO2: mainly traffic and other combustion
  - SO2: mainly coal (power, industry)
  - CO: incomplete combustion, including burning biomass
  - Coarse PM (PM10 − PM2.5): mainly dust (roads, construction)
- **Read across cities:** the rank correlation of the PM2.5 factor (*Z*) with
  each pollutant's increment. A city whose PM2.5 increment comes with a large
  NO2 increment leans traffic; with SO2, coal; with coarse PM, dust.
- **The emissions inventory** (EDGAR, latest year, 0.1°): each city's emissions
  per km² by sector, within 10 km of its centre, against *Z*. A positive rank
  correlation is expected if *Z* is the city's own pollution.

## 4. The monitors' problem

If a whole region's monitors read low, the **city's own factor (a ratio of city
to ring) mostly survives**, because the ring stations are run by the same state
agencies. The **region factor doesn't**: it is a level, and a low-reading region
looks cleaner than it is. That would understate the place share for the plain.

So:

- **Sensitivity A:** the region factor from the CAMS model, averaged over each
  ring (Open-Meteo's air-quality API, already used for the India map), instead
  of the ring monitors.
- If section 1's verdict differs between monitors and CAMS, the headline is
  **"not settled: it depends on whether the plain's monitors are right"**, and
  both are shown.
- **Sensitivity B:** the plain cities left out, all together.
- Every plain city's result carries a note pointing to this section.

## 5. Other checks (reported, can't change the verdict)

- **Fires and the region:** in November, the regression of daily ln Ring on the
  previous day's fire count within 500 km in the upwind 90° sector (from the
  city's daily dominant wind direction; NASA FIRMS, a new download, as the
  project's fire data covers only Punjab and Haryana). It gives a rough share of the region's
  air that arrives with crop smoke. Diwali falls in the same weeks, so this is
  indicative only.
- **The lockdown, shown beside the split.** The weather-adjusted fall in PM2.5
  from 25 March – 31 May 2019 to the same dates in 2020, for the 7 cities with
  at least 2 stations covering both (Delhi, Bengaluru, Hyderabad, Lucknow,
  Jaipur, Chennai, Kolkata). If *Z* is the city's own pollution, cities with a
  larger *Z* should have fallen more. Seven cities are too few for a test, it's a
  different season and six years earlier, so it's shown as a plot with no
  correlation or conclusion.
- **Each city left out in turn.**
- **Ring radius** 40–350 km instead of 40–250 km, and 40–150 km for the cities
  that have enough stations that close (about 10). Each is compared with the main
  ring on the same cities.

## 6. The pilot winter

Winter 2025–26's city averages have been seen, so it can't test anything. It is
used, once, to run the whole pipeline end to end and catch errors. Its results
are published as a pilot, labelled as such.

**Any change to this plan after the pilot** goes in a dated amendment saying
what the pilot showed. It must be committed **before** any winter 2026–27 value
outside Delhi is loaded. Only the main winter's run counts.

## What we'll say

| Result | Wording |
|---|---|
| Mostly the place | "Across Indian cities, winter PM2.5 mostly goes with the place: its weather and the region's air. A city acting alone can change only part of it." |
| Both | "Place and people both matter: a city's weather and region set a high floor, and what it adds on top is large enough to be worth cutting." |
| Mostly the people | "Cities differ mainly in what they add themselves, so local action can make a large difference." |
| Not settled, monitors | "The answer depends on whether the plain's monitors are right; by monitors it's *X*, by the model *Y*." |

Whatever the verdict, the per-city numbers are shown, because the answer can
differ between cities even when the overall verdict is clear.

## What this can't show

- **True source apportionment.** The fingerprints suggest which kinds of
  source; only chemical analysis of filter samples can say how much each adds.
- **Where the region's air comes from**, beyond the rough fire share. It
  includes other cities' and rural emissions.
- **What a policy would achieve.** A city's own factor is what it adds now, not
  what a given measure would remove.
- **Rural air.** Ring stations are in towns, not countryside.
- **Small cities.** Only cities with enough stations around them are in.

## Changes

Any change after this file is committed goes in a dated amendment below, saying
what had been seen by then.
