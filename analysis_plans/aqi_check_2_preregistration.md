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

## Result, 19 December 2026: FAIL

19 of 27 stations were in CPCB's category (25 needed); the median gap was 3.5%
(`results/aqi_check_2.csv`). Outside Delhi it was 15 of 17 and 1.4%; in Delhi 4
of 10 and 15.0%. **PM2.5 stays the main number on Latest readings.** As
promised, there is no third try.

**Timing.** The rules were written at about 23:12 IST on 18 December. The
snapshot was saved at about 23:40 and the rules committed at 23:48, so the commit
doesn't prove the order. No values from the snapshot were compared before
19 December.

**Why, seen after the result.** The readings agree; the averaging doesn't. CPCB's
published method averages the day's PM2.5 and converts that to an index, which is
what we did. The data.gov.in feed appears to convert each hour to an index and
average those. Doing the same to our hourly PM2.5 gives the feed's number to
within 1 point at the median station and 10 at the worst, over 45 station-days in
the two checks (R K Puram: 278 against 277, where the published method gives
313). The two differ most when the air changes a lot within a day, as Delhi's
did. This explains the failure. It doesn't reverse it.
