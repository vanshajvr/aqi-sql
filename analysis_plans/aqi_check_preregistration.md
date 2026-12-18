# Does our AQI agree with CPCB's?

Written 18 December 2026, before any of the readings or index values it compares
were loaded. The test decides whether the site may show an AQI as its main
number on Latest readings.

## The question

If we compute India's AQI from OpenAQ's hourly readings with CPCB's published
method, do we get the index CPCB itself published for the same station and the
same 24 hours?

## Pass mark

Both must hold, over 20 stations:

1. **Same category** (Good to Severe) as CPCB at **18 or more of 20**.
2. **Median absolute gap of 10% or less** of CPCB's AQI.

Pass: AQI may become the main number, with the size of the gap stated. Fail:
PM2.5 stays the main number, and the reason is reported. The secondary results
below explain a result; they can't change it.

## Data

- **CPCB's side:** data.gov.in's feed, as saved to BigQuery at 00:06 IST on
  17 December 2026 (568 stations), covering the 24 hours to 23:00 IST on
  16 December. Its averages are sub-indices. A station's AQI is the highest of
  them, with at least 3 pollutants, one of them PM2.5 or PM10. It is the only
  complete all-India snapshot so far, so this is **one day**.
- **Our side:** OpenAQ's hourly values for the same station and the same 24 hours.

## Stations

- **16 outside Delhi**, one per city, each more than 350 km from all 19 cities of
  the India winter and "place or people?" plans. Those plans keep this winter's
  values for their cities and the stations around them unopened until
  28 February 2027; 350 km is their widest ring, so none of theirs are loaded.
  The cost: the northern plain is represented only by Delhi.
- **4 in Delhi**, whose values are not restricted.
- Drawn in random order (seed 20261216). A station is skipped, and counted as
  skipped, if CPCB gave no AQI, if no OpenAQ location is within 1 km of it, or if
  OpenAQ has too little data for an AQI. The next in order replaces it.

## Our AQI

- `aqi.py`, unchanged (CPCB's breakpoints; highest sub-index; at least 3
  pollutants, one of them PM2.5 or PM10).
- PM2.5, PM10, NO2, SO2: mean of the 24 hours, with at least 16.
- CO and O3: highest 8-hour mean, each with at least 6 hours.
- Units: the rules in `prepare_openaq.py`, found on Delhi, applied unchanged.
  Values of 0 or less, and PM above 999, are dropped.
- If a pollutant has several sensors, the one with the most hours.
- NH3 is in CPCB's index but not in OpenAQ, so ours never includes it.

## Secondary, reported either way

Gap per pollutant; whether the same pollutant is worst; the result with 24-hour
means for CO and O3; how many stations were skipped and why.

## Amendment, 18 December 2026 (before any result was computed or seen)

The first two runs stopped at the third station because OpenAQ answered "500" for
one sensor on every endpoint. A sensor that still fails after four tries counts
as having no data, and is listed in the output. Nothing else changes.

## Result, 18 December 2026: no verdict (19 of the 20 stations)

The cities outside every ring ran out at 15, so the check ended one station
short. 17 of 19 were in CPCB's category and the median gap was 2.1%
(`results/aqi_check.csv`). It is not counted as a pass.

One miss (Patia, Bhubaneswar: 128 against 66) came from ozone. CPCB's feed looks
closer to a plain 24-hour mean than to the highest 8-hour mean its method
describes. With 24-hour means for ozone and CO it would have been 18 of 19, but
that was seen after the answers, so it is tested on new data in
`aqi_check_2_preregistration.md`.
