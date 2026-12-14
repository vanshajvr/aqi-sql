"""
india_winter.py

Runs the pre-registered tests in analysis_plans/india_winter_preregistration.md
and writes results/india_winter_test.csv (verdicts and intervals) and
results/india_winter_cities.csv (the per-city table).

The point estimates come from queries/29-32. Python adds only the intervals,
and first checks that it reproduces the SQL from the station data, so the
resampling can't drift from the queries.

Bootstrap: 2,000 replicates, seed 42. Each one resamples calendar weeks (the
same weeks for every city, because weather is shared) and panel stations within
each city. A day's validity (2 stations, common days, weather buckets) is
settled on the real data and kept.

Run after fetch_data.py:
    python3 india_winter.py
"""
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent
DB_PATH = ROOT / "data" / "aqi.db"
QUERIES = ROOT / "queries"
RESULTS = ROOT / "results"
WINTER = ("2025-11-01", "2026-02-28")
EDGE_DAYS = 7                       # the 15-day average needs a week either side
REPLICATES, SEED = 2000, 42
DIVIDE_MIN, REACH_PLAIN, REACH_DELHI = 1.25, 0.70, 0.50
MIXING_EDGES, WIND_EDGES = [250, 350, 450, 600, 800], [5, 8, 12]


# ---------- the plan's decision rules (tested) ----------

def band(reach, plain_at=REACH_PLAIN):
    if reach >= plain_at:
        return "The whole plain's problem"
    if reach <= REACH_DELHI:
        return "Mainly Delhi's problem"
    return "Shared, but clearly worst in Delhi"


def verdict(reach, reach_ci, divide_ci, plain_at=REACH_PLAIN):
    if divide_ci[0] <= DIVIDE_MIN:
        return "No clear plain-rest divide"
    here = band(reach, plain_at)
    if any(band(end, plain_at) != here for end in reach_ci):
        return f"Not settled (leaning: {here})"
    return here


def weather_reading(share):
    return "Mostly the lid" if share >= 0.5 else "Partly the lid" if share >= 0.2 else "Mostly not the lid"


# ---------- data ----------

def sql(conn, name):
    return pd.read_sql_query((QUERIES / name).read_text(), conn)


def station_matrices(conn, dates):
    """city -> (dates x panel stations) PM2.5, blank on days without 2 stations."""
    df = pd.read_sql_query("""SELECT pa.city, p.site_id, p.date, p.pm25 FROM india_pm25 p
                              JOIN india_panel pa USING (site_id, source) WHERE p.source = 'OpenAQ'""", conn)
    out = {}
    for city, g in df.groupby("city"):
        m = g.pivot(index="date", columns="site_id", values="pm25").reindex(dates).to_numpy(float, copy=True)
        m[np.sum(~np.isnan(m), axis=1) < 2] = np.nan
        out[city] = m
    return out


def delhi_cpcb(conn, dates):
    df = pd.read_sql_query("SELECT station_id, date, pm25 FROM readings_cpcb WHERE pm25 IS NOT NULL", conn)
    m = df.pivot(index="date", columns="station_id", values="pm25").reindex(dates)
    inside = m.loc[WINTER[0]:WINTER[1]]
    m = m.loc[:, inside.notna().sum() >= 0.75 * inside.notna().any(axis=1).sum()].to_numpy(float, copy=True)
    m[np.sum(~np.isnan(m), axis=1) < 2] = np.nan
    return m


def row_mean(m):
    ok = ~np.isnan(m)
    n = ok.sum(axis=1)
    return np.divide(np.where(ok, m, 0).sum(axis=1), n, out=np.full(len(m), np.nan), where=n > 0)


def wmean(x, w):
    ok = ~np.isnan(x) & (w > 0)
    return np.sum(x[ok] * w[ok]) / np.sum(w[ok]) if ok.any() else np.nan


# ---------- the statistics, each on city series + day weights ----------

def reach_divide(series, w, plain, rest, average=np.median):
    means = {c: wmean(series[c], w) for c in ["Delhi", *plain, *rest]}
    p, r = average([means[c] for c in plain]), average([means[c] for c in rest])
    return p / means["Delhi"], p / r


def same_weather(series, w, bins, used, plain, rest):
    """(raw gap, same-weather gap, weather's share)"""
    def group(cities):
        x = np.concatenate([np.log(series[c]) for c in cities])
        b = np.concatenate([bins[c] for c in cities])
        ww = np.tile(w, len(cities)) * np.isin(b, used) * ~np.isnan(x)
        return np.where(ww > 0, x, 0), b, ww
    (xp, bp, wp), (xr, br, wr) = group(plain), group(rest)
    raw = np.sum(xp * wp) / wp.sum() - np.sum(xr * wr) / wr.sum()
    total = weight = 0
    for k in used:
        ip, ir = wp * (bp == k), wr * (br == k)
        if ip.sum() and ir.sum():
            total += ip.sum() * (np.sum(xp * ip) / ip.sum() - np.sum(xr * ir) / ir.sum())
            weight += ip.sum()
    same = total / weight
    return np.exp(raw), np.exp(same), 1 - same / raw


def anomalies(x):
    """ln minus its centred 15-day mean, where at least 8 days are present."""
    ln = np.log(x)
    ok = ~np.isnan(ln)
    k = np.ones(2 * EDGE_DAYS + 1)
    n = np.convolve(ok, k, "same")
    mean = np.convolve(np.where(ok, ln, 0), k, "same") / np.maximum(n, 1)
    return np.where(ok & (n >= 8), ln - mean, np.nan)


def correlation(x, y, w):
    ok = ~np.isnan(x) & ~np.isnan(y) & (w > 0)
    x, y, w = x[ok], y[ok], w[ok] / w[ok].sum()
    dx, dy = x - np.sum(w * x), y - np.sum(w * y)
    return np.sum(w * dx * dy) / np.sqrt(np.sum(w * dx**2) * np.sum(w * dy**2))


def together(series, w, plain, rest):
    a = {c: anomalies(series[c]) for c in ["Delhi", *plain, *rest]}
    r = {c: correlation(a["Delhi"], a[c], w) for c in [*plain, *rest]}
    p, o = np.median([r[c] for c in plain]), np.median([r[c] for c in rest])
    return p, o, p - o


def main():
    conn = sqlite3.connect(DB_PATH)
    q29, q30, q31, q32 = (sql(conn, n) for n in ("29_india_winter.sql", "30_india_same_weather.sql",
                                                 "31_india_moves_together.sql", "32_india_stubble_weeks.sql"))
    start, end = pd.Timestamp(WINTER[0]), pd.Timestamp(WINTER[1])
    edge = pd.Timedelta(days=EDGE_DAYS)
    days = pd.date_range(start - edge, end + edge)
    dates = days.strftime("%Y-%m-%d")
    winter = (days >= start) & (days <= end)
    mats = station_matrices(conn, dates)
    mats["Delhi (CPCB)"] = delhi_cpcb(conn, dates)
    group = q29.set_index("city").city_group
    plain, rest = list(group[group == "Plain"].index), list(group[group == "Rest"].index)

    real = {c: row_mean(m) for c, m in mats.items()}
    cities = list(group.index)
    common = winter & (np.sum([~np.isnan(real[c]) for c in cities], axis=0) >= 15)
    wx = pd.read_sql_query("SELECT * FROM india_weather", conn)
    bins = {}
    for c in [*plain, *rest]:
        g = wx[wx.city == c].drop_duplicates("date").set_index("date").reindex(dates)
        b = (np.digitize(g.mixing_height_mean_m, MIXING_EDGES) + 1) * 10 + np.digitize(g.wind_speed_kmh, WIND_EDGES) + 1
        bins[c] = np.where((g.rain_mm < 1) & g.mixing_height_mean_m.notna(), b, 0)
    used = list((q30.mixing_bin * 10 + q30.wind_bin)[q30.counts == 1])

    def statistics(series, w):
        """Every pre-registered number for one set of city series and day weights."""
        wc = w * common
        cpcb = {**series, "Delhi": series["Delhi (CPCB)"]}
        s = {"main": reach_divide(series, wc, plain, rest),
             "Kolkata counted as plain": reach_divide(series, wc, [*plain, "Kolkata"], rest),
             "Delhi from CPCB": reach_divide(cpcb, wc, plain, rest),
             "Means instead of medians": reach_divide(series, wc, plain, rest, np.mean)}
        s.update({f"Without {c}": reach_divide(series, wc, [p for p in plain if p != c], rest) for c in plain})
        s["weather"] = same_weather(series, w * winter, bins, used, plain, rest)
        s["together"] = together(series, w * winter, plain, rest)
        return s

    point = statistics(real, np.ones(len(days)))

    # the Python must reproduce the SQL before its intervals mean anything
    m = q29.set_index("city")
    for c in cities:
        assert abs(wmean(real[c], common.astype(float)) - m.mean_pm25[c]) < 0.06, c
    u = q30[q30.counts == 1]
    sql_same = np.exp(np.average(np.log(u.plain_pm25 / u.rest_pm25), weights=u.plain_days))
    assert abs(sql_same - point["weather"][1]) < 0.01
    r31 = q31.set_index("city").correlation
    assert abs(r31[plain].median() - point["together"][0]) < 0.002

    rng = np.random.default_rng(SEED)
    week = np.array([d.isocalendar()[0] * 100 + d.isocalendar()[1] for d in days])
    weeks = np.unique(week[winter])
    reps = []
    for _ in range(REPLICATES):
        drawn = pd.Series(rng.choice(weeks, len(weeks))).value_counts()
        w = np.array([drawn.get(k, 0) for k in week], float)
        series = {}
        for c, mat in mats.items():
            pick = rng.integers(0, mat.shape[1], mat.shape[1])
            series[c] = row_mean(mat[:, pick])
        reps.append(statistics(series, w))

    def ci(key, i):
        return tuple(np.nanpercentile([r[key][i] for r in reps], [2.5, 97.5]))

    out = []

    def add(section, measure, value, interval=None, note=""):
        out.append({"section": section, "measure": measure, "value": value if isinstance(value, str) else round(value, 3),
                    "ci_low": round(interval[0], 3) if interval else "", "ci_high": round(interval[1], 3) if interval else "",
                    "note": note})

    add("1 primary", "Reach (plain median / Delhi)", point["main"][0], ci("main", 0))
    add("1 primary", "Divide (plain median / rest median)", point["main"][1], ci("main", 1))
    add("1 primary", "VERDICT", verdict(point["main"][0], ci("main", 0), ci("main", 1)), note=f"{int(common.sum())} common days")
    for t in (0.60, 0.80):
        add("1 threshold check", f"Verdict with {t:.2f} in place of 0.70", verdict(point["main"][0], ci("main", 0), ci("main", 1), t))
    for k in point:
        if k not in ("main", "weather", "together"):
            add("1 sensitivity", f"{k}: Reach", point[k][0], ci(k, 0),
                f"Divide {point[k][1]:.2f}; {verdict(point[k][0], ci(k, 0), ci(k, 1))}")

    raw, same, share = point["weather"]
    held = u.plain_days.sum() / q30.plain_days.sum()
    add("2 weather", "Raw gap (plain / rest)", raw, ci("weather", 0), f"{held:.0%} of the plain's dry days in buckets that count")
    add("2 weather", "Same-weather gap", same, ci("weather", 1))
    if held >= 0.5 and raw >= 1.25:
        add("2 weather", "Weather's share", share, ci("weather", 2), weather_reading(share))
    else:
        add("2 weather", "Weather's share", "Not computed", note="the plan's conditions aren't met")

    p, o, diff = point["together"]
    add("3 together", "Median correlation with Delhi, plain", p, ci("together", 0))
    add("3 together", "Median correlation with Delhi, rest", o, ci("together", 1))
    add("3 together", "Plain minus rest", diff, ci("together", 2))
    add("3 together", "VERDICT", "The plain moves as one" if p >= 0.40 and ci("together", 2)[0] > 0 else "Not shown")

    # Patna's extra stations opened in December 2019, so its window (and both
    # cities' panels within it) starts in January, as the plan says
    old = pd.read_sql_query("""SELECT s.city, p.site_id, p.date, p.pm25 FROM india_pm25 p
                               JOIN india_stations s USING (site_id) WHERE p.source = 'Kaggle'""", conn)
    for city, since in (("Lucknow", "2019-11-01"), ("Patna", "2020-01-01")):
        pair = {}
        for c in (city, "Delhi"):
            wide = old[(old.city == c) & (old.date >= since)].pivot(index="date", columns="site_id", values="pm25")
            steady = wide.loc[:, wide.notna().mean() >= 0.75]
            pair[c] = steady.mean(axis=1)[steady.notna().sum(axis=1) >= 2]
        pair = pd.DataFrame(pair).dropna()
        add("5 winter 2019-20", f"{city} / Delhi", pair[city].mean() / pair.Delhi.mean(),
            note=f"{len(pair)} days from {since}; supporting evidence, no verdict")

    table = q29.merge(q31[["city", "km_from_delhi", "correlation"]], on="city", how="left").merge(
        q32[["city", "excess_ratio"]].rename(columns={"excess_ratio": "stubble_weeks_excess"}), on="city", how="left")
    RESULTS.mkdir(exist_ok=True)
    result = pd.DataFrame(out)
    result.to_csv(RESULTS / "india_winter_test.csv", index=False)
    table.to_csv(RESULTS / "india_winter_cities.csv", index=False)
    pd.set_option("display.width", 220, "display.max_colwidth", 80, "display.max_columns", 20)
    print(table.to_string(index=False), "\n")
    print(result.to_string(index=False), "\n")
    print(q30.to_string(index=False))


if __name__ == "__main__":
    main()
