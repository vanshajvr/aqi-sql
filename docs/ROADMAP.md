# Future scope

What I'd test next, and why.

[← Back to the README](../README.md) · [The site](SITE.md) · [Method](METHOD.md) · [Running it](RUNNING.md)

**At a glance**

| When | What |
|---|---|
| After 28 Feb 2027 | Re-run "then vs now" and the India test on winter 2026–27 |
| March 2027 | Score the alert on the real forecasts logged this winter |
| Through winter 2026–27 | Track the gap between monitors and the CAMS model, city by city |
| Not scheduled | Temperature and pollution, NCAP, smoke reach, evening fires, 2024's missing mixing height, archived forecasts |

## Watching the trend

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

## Beyond Delhi: pollution across India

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

## Smaller ideas

- **Re-score past winters with archived forecasts.** Open-Meteo keeps old
  forecast runs (from about 2022), so the recent winters' alert tests could
  be repeated with the forecast that was actually available, without waiting
  for the live log.
