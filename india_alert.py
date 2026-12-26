"""
india_alert.py

The India "bad air tomorrow" test, by analysis_plans/india_alert_preregistration.md.

    python3 india_alert.py tune    # 2015 - 24 Mar 2020: pick T and H per region
    python3 india_alert.py test    # 2025-26: score them, once the plan holds them

Tuning cities are every city outside Delhi with PM2.5 in the Kaggle data, with
the India winter plan's value checks (drop_bad_values, drop_stuck) applied.
Their weather (ERA5 via Open-Meteo, at the centres below) is downloaded once
into data/seed/india_alert_weather.csv. The test uses the India winter plan's
cleaned files, without the stations it dropped.

A pair (today, tomorrow) needs consecutive calendar days, a city-day on both,
and tomorrow's mixing height and rain.
"""
import re
import sys
import time
from math import sqrt

import pandas as pd
import requests

from fetch_india import drop_bad_values, drop_stuck
from india_coverage import KAGGLE, ROOT

PLAN = ROOT / "analysis_plans" / "india_alert_preregistration.md"
SEED = ROOT / "data" / "seed"
TRAIN_WEATHER = SEED / "india_alert_weather.csv"
RESULTS = ROOT / "results"
TRAIN = ("2015-01-01", "2020-03-24")
TEST = ("2025-03-01", "2026-09-30")
BAD, RAIN_BELOW = 120, 1
T_GRID, H_GRID = (60, 75, 90, 105), (450, 550, 700, 850, 1000)
MAX_FALSE, MIN_RECALL, MIN_ONSETS = 4, 0.5, 20
PLAIN_STATES = {"Punjab", "Haryana", "Chandigarh", "Uttar Pradesh", "Bihar"}
TRAIN_MIN_STATIONS, TEST_MIN_STATIONS = 1, 2

# Centres of the Kaggle cities with PM2.5 outside Delhi (lat, lon)
TRAIN_CITIES = {
    "Ahmedabad": (23.03, 72.58), "Aizawl": (23.73, 92.72), "Amaravati": (16.51, 80.52),
    "Amritsar": (31.63, 74.87), "Bengaluru": (12.97, 77.59), "Bhopal": (23.26, 77.41),
    "Brajrajnagar": (21.82, 83.92), "Chandigarh": (30.74, 76.78), "Chennai": (13.08, 80.27),
    "Coimbatore": (11.02, 76.96), "Ernakulam": (9.98, 76.28), "Gurugram": (28.46, 77.03),
    "Guwahati": (26.14, 91.74), "Hyderabad": (17.39, 78.48), "Jaipur": (26.91, 75.80),
    "Jorapokhar": (23.71, 86.41), "Kochi": (9.93, 76.27), "Kolkata": (22.57, 88.36),
    "Lucknow": (26.85, 80.95), "Mumbai": (19.07, 72.88), "Patna": (25.60, 85.13),
    "Shillong": (25.58, 91.89), "Talcher": (20.95, 85.23), "Thiruvananthapuram": (8.52, 76.94),
    "Visakhapatnam": (17.72, 83.30),
}
# The test cities' states (the India winter plan's 18 outside Delhi)
TEST_STATES = {
    "Chandigarh": "Chandigarh", "Agra": "Uttar Pradesh", "Kanpur": "Uttar Pradesh",
    "Lucknow": "Uttar Pradesh", "Varanasi": "Uttar Pradesh", "Patna": "Bihar",
    "Jaipur": "Rajasthan", "Ahmedabad": "Gujarat", "Bhopal": "Madhya Pradesh",
    "Nagpur": "Maharashtra", "Mumbai": "Maharashtra", "Pune": "Maharashtra",
    "Hyderabad": "Telangana", "Bengaluru": "Karnataka", "Chennai": "Tamil Nadu",
    "Thiruvananthapuram": "Kerala", "Kolkata": "West Bengal", "Guwahati": "Assam",
}


def region(state):
    return "Plain" if state in PLAIN_STATES else "Rest"


# ---------- data ----------

def fetch_train_weather():
    rows = []
    for city, (lat, lon) in TRAIN_CITIES.items():
        for attempt in range(4):
            r = requests.get("https://archive-api.open-meteo.com/v1/archive", timeout=120, params={
                "latitude": lat, "longitude": lon, "start_date": TRAIN[0], "end_date": "2020-03-25",
                "timezone": "Asia/Kolkata", "daily": "precipitation_sum", "hourly": "boundary_layer_height"})
            if r.ok:
                break
            time.sleep(30 * (attempt + 1))
        r.raise_for_status()
        data = r.json()
        h = pd.DataFrame(data["hourly"])
        g = h.groupby(h.time.str[:10]).boundary_layer_height.agg(["mean", "count"])
        d = pd.DataFrame(data["daily"]).set_index("time")
        rows.append(pd.DataFrame({"city": city, "date": d.index,
                                  "mixing_height_mean_m": g["mean"].where(g["count"] >= 18).round().reindex(d.index).values,
                                  "rain_mm": d.precipitation_sum.values}))
        print(f"  weather: {city}", flush=True)
        time.sleep(3)
    out = pd.concat(rows)
    out.to_csv(TRAIN_WEATHER, index=False)
    return out


def city_days(stations_daily, min_stations):
    """Station rows (city, date, pm25) -> one mean per city-day with enough stations."""
    g = stations_daily.groupby(["city", "date"]).pm25.agg(["mean", "size"]).reset_index()
    return g[g["size"] >= min_stations].rename(columns={"mean": "pm25"})[["city", "date", "pm25"]]


def train_data():
    st = pd.read_csv(KAGGLE / "stations.csv")
    kd = pd.read_csv(KAGGLE / "station_day.csv", usecols=["StationId", "Date", "PM2.5"]).dropna()
    kd = kd.merge(st[["StationId", "City", "State"]]).rename(
        columns={"StationId": "site_id", "Date": "date", "PM2.5": "pm25", "City": "city", "State": "state"})
    kd = kd[(kd.city != "Delhi") & kd.date.between(*TRAIN)]
    states = kd.groupby("city").state.first()
    clean = drop_stuck(drop_bad_values(kd))
    days = city_days(clean, TRAIN_MIN_STATIONS)
    weather = pd.read_csv(TRAIN_WEATHER) if TRAIN_WEATHER.exists() else fetch_train_weather()
    days["region"] = days.city.map(states).map(region)
    return days, weather


def test_data():
    stations = pd.read_csv(SEED / "india_stations.csv")
    keep = stations[stations.dropped_because.isna()].site_id
    pm = pd.read_csv(SEED / "india_pm25_daily.csv")
    pm = pm[pm.site_id.isin(keep) & (pm.source == "OpenAQ") & pm.date.between(*TEST)]
    pm = pm.merge(stations[["site_id", "city"]].drop_duplicates())
    pm = pm[pm.city.isin(TEST_STATES)]
    days = city_days(pm, TEST_MIN_STATIONS)
    days["region"] = days.city.map(TEST_STATES).map(region)
    return days, pd.read_csv(SEED / "india_weather_daily.csv")


# ---------- rules (pure, tested) ----------

def pairs(days, weather):
    """One row per city and today, with tomorrow's PM2.5 and weather."""
    d = days.sort_values(["city", "date"]).copy()
    d["next_date"] = d.groupby("city").date.shift(-1)
    d["pm25_tomorrow"] = d.groupby("city").pm25.shift(-1)
    d = d[pd.to_datetime(d.next_date) - pd.to_datetime(d.date) == pd.Timedelta(days=1)]
    w = weather.rename(columns={"date": "next_date", "mixing_height_mean_m": "mix_tomorrow",
                                "rain_mm": "rain_tomorrow"})[["city", "next_date", "mix_tomorrow", "rain_tomorrow"]]
    d = d.merge(w, on=["city", "next_date"]).dropna(subset=["mix_tomorrow", "rain_tomorrow"])
    d["bad"] = d.pm25_tomorrow > BAD
    d["onset"] = d.bad & (d.pm25 <= BAD)
    d["month"] = pd.to_datetime(d.date).dt.month
    return d.reset_index(drop=True)


def tuned_alert(p, t, h):
    return (p.pm25 > t) & (p.mix_tomorrow < h) & (p.rain_tomorrow < RAIN_BELOW)


ALTERNATIVES = {
    "A calendar Nov-Jan": lambda p: p.month.isin([11, 12, 1]),
    "C today > 90": lambda p: p.pm25 > 90,
    "E Delhi's rule": lambda p: tuned_alert(p, 90, 550),
}


def wilson(k, n, z=1.96):
    if n == 0:
        return (None, None)
    c = (k / n + z * z / (2 * n)) / (1 + z * z / n)
    half = z * sqrt(k / n * (1 - k / n) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (round(c - half, 3), round(c + half, 3))


def score(p, alert):
    n, onsets = len(p), int(p.onset.sum())
    warned = int((alert & p.onset).sum())
    false = int((alert & ~p.bad).sum())
    lo, hi = wilson(warned, onsets)
    return {"pairs": n, "onsets": onsets, "onsets_warned": warned,
            "onset_recall": round(warned / onsets, 3) if onsets else None,
            "recall_low": lo, "recall_high": hi, "alerts": int(alert.sum()),
            "false_per_30": round(30 * false / n, 2) if n else None}


def tune(p):
    """The grid, scored; the chosen (T, H) or None if none keeps false alerts within MAX_FALSE."""
    rows = [{"T": t, "H": h, **score(p, tuned_alert(p, t, h))} for t in T_GRID for h in H_GRID]
    grid = pd.DataFrame(rows)
    ok = grid[grid.false_per_30 <= MAX_FALSE]
    if ok.empty:
        return grid, None
    best = ok.sort_values(["onset_recall", "false_per_30", "H", "T"], ascending=[False, True, True, False]).iloc[0]
    return grid, (int(best["T"]), int(best["H"]))


def verdict(tuned, others):
    """Others over the false-alert limit aren't a bar to beat (the plan's amendment)."""
    if tuned["onsets"] < MIN_ONSETS:
        return "not enough onsets"
    passes = (tuned["onset_recall"] >= MIN_RECALL and tuned["false_per_30"] <= MAX_FALSE
              and all(tuned["onsets_warned"] > o["onsets_warned"]
                      for o in others if o["false_per_30"] <= MAX_FALSE))
    return "PASS" if passes else "FAIL"


def chosen_from_plan(text):
    """{'Plain': (T, H) or None, 'Rest': ...} from the plan's 'Chosen thresholds' section."""
    found = {}
    for reg in ("Plain", "Rest"):
        m = re.search(rf"^- \*\*{reg}:\*\* (?:T = (\d+) µg/m³, H = (\d+) m|none)", text, re.M)
        if m:
            found[reg] = (int(m.group(1)), int(m.group(2))) if m.group(1) else None
    return found


# ---------- commands ----------

def run_tune():
    days, weather = train_data()
    p = pairs(days, weather)
    out = []
    for reg, part in p.groupby("region"):
        grid, best = tune(part)
        out.append(grid.assign(region=reg, chosen=[(r.T, r.H) == best for r in grid.itertuples()]))
        print(f"{reg}: {part.city.nunique()} cities, {len(part)} pairs, {int(part.onset.sum())} onsets"
              f" -> chosen {best}")
        if best:
            print("   ", score(part, tuned_alert(part, *best)))
    pd.concat(out).to_csv(RESULTS / "india_alert_tuning.csv", index=False)


def run_test():
    chosen = chosen_from_plan(PLAN.read_text())
    if set(chosen) != {"Plain", "Rest"}:
        sys.exit("The plan has no chosen thresholds yet: add and commit them first.")
    days, weather = test_data()
    p = pairs(days, weather)
    rows = []
    for reg, part in p.groupby("region"):
        others = {name: score(part, rule(part)) for name, rule in ALTERNATIVES.items()}
        if chosen[reg]:
            tuned = score(part, tuned_alert(part, *chosen[reg]))
            v = verdict(tuned, [others["A calendar Nov-Jan"], others["C today > 90"]])
        else:
            tuned, v = None, "FAIL (no rule met the false-alert limit in tuning)"
        print(f"{reg}: {v}")
        for name, s in [("tuned", tuned), *others.items()]:
            if s:
                rows.append({"region": reg, "rule": name, "level": "region", **s})
                print(f"  {name}: {s}")
        for city, c in part.groupby("city"):
            rules = [("E Delhi's rule", ALTERNATIVES["E Delhi's rule"])]
            if chosen[reg]:
                rules.insert(0, ("tuned", lambda q, th=chosen[reg]: tuned_alert(q, *th)))
            for name, rule in rules:
                rows.append({"region": reg, "rule": name, "level": city, **score(c, rule(c))})
        rows.append({"region": reg, "rule": "VERDICT", "level": v})
    pd.DataFrame(rows).to_csv(RESULTS / "india_alert_test.csv", index=False)


if __name__ == "__main__":
    {"tune": run_tune, "test": run_test}[sys.argv[1]]()
