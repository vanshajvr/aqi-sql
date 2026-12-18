# Does our AQI agree with CPCB's? Second check

Written on the evening of 18 December 2026, before the snapshot it uses was
recorded. The first check (`aqi_check_preregistration.md`) ended without a
verdict. This one is final: there is no third try.

Everything is as in the first check, including its amendment about sensors
OpenAQ can't serve, except for the following.

## What changes

1. **Ozone and CO use the 24-hour mean**, with at least 16 hours, like the other
   pollutants. The first check suggested CPCB's feed does this for ozone; for CO
   it was unclear.
2. **New data.** The nightly data.gov.in snapshot of 18 December 2026 (due at
   23:30 IST). If it has under 3,000 rows, the next nightly snapshot that is
   complete. Our side covers the 24 hours up to the time stamped on the feed, and
   is fetched at least 12 hours after it, because OpenAQ fills hours in late.
3. **More stations.** Every usable station more than 350 km from the study
   cities, not one per city, and 10 in Delhi that the first check didn't use, in
   random order (same seed). "Usable" is the first check's rule. Most of the
   stations outside Delhi were in the first check too: the day is new, the places
   mostly aren't.

## Pass mark

Both must hold, over at least 25 stations:

1. **Same category** as CPCB at **90% or more** of them.
2. **Median absolute gap of 10% or less** of CPCB's AQI.

Pass: AQI may become the main number on Latest readings, with the size of the gap
stated and PM2.5 shown where a station has no AQI. Fail, or fewer than 25
stations: PM2.5 stays the main number.

## Limits that stay

One day each. The northern plain is represented only by Delhi. The Delhi and
outside results are also reported separately, because a pooled figure could hide
a weak half.
