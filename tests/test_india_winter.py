"""Tests for the India winter comparison: cleaning rules, loader, verdicts and
queries 29-32, on small hand-made data."""
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from fetch_data import load_india
from fetch_india import GROUP_OF, drop_bad_values, drop_stuck, odd_stations
from india_winter import anomalies, correlation, same_weather, verdict

QUERIES = Path(__file__).parent.parent / "queries"
WINTER = ("2025-11-01", "2026-02-28")


def days(start, n):
    return pd.date_range(start, periods=n).strftime("%Y-%m-%d")


def test_bad_and_stuck_values_are_dropped():
    df = pd.DataFrame({"site_id": "A", "date": days("2025-11-01", 9),
                       "pm25": [0, 1000, 50.01, 50.02, 49.98, 60, 60, 70, 80]})
    assert drop_stuck(drop_bad_values(df)).pm25.tolist() == [60, 60, 70, 80]    # 3 in a row go, 2 stay
    gap = pd.DataFrame({"site_id": "A", "date": ["2025-11-01", "2025-11-02", "2025-11-04"], "pm25": [50.0] * 3})
    assert len(drop_stuck(gap)) == 3                                            # not consecutive


def test_a_station_far_from_its_citys_others_is_flagged_only_with_three_or_more():
    def city(name, levels):
        return [(name, f"{name}{i}", d, v) for i, v in enumerate(levels) for d in days("2025-11-01", 10)]
    df = pd.DataFrame(city("X", [50, 60, 200]) + city("Y", [50, 400]), columns=["city", "site_id", "date", "pm25"])
    assert list(odd_stations(df, WINTER)) == ["X2"]


@pytest.mark.parametrize("reach, reach_ci, divide_ci, expected", [
    (0.8, (0.75, 0.9), (1.5, 2), "The whole plain's problem"),
    (0.8, (0.65, 0.9), (1.5, 2), "Not settled (leaning: The whole plain's problem)"),
    (0.6, (0.55, 0.65), (1.5, 2), "Shared, but clearly worst in Delhi"),
    (0.4, (0.3, 0.5), (1.3, 2), "Mainly Delhi's problem"),
    (0.9, (0.8, 1.0), (1.25, 2), "No clear plain-rest divide"),                 # checked first
])
def test_verdicts_follow_the_plan(reach, reach_ci, divide_ci, expected):
    assert verdict(reach, reach_ci, divide_ci) == expected


def test_same_weather_gap_removes_a_weather_only_difference():
    """Both cities read 100 under a low lid and 50 under a high one; the plain
    just has more low-lid days. The whole gap is weather."""
    low, high = 11, 61
    bins = {"P": np.array([low] * 9 + [high]), "R": np.array([low] + [high] * 9)}
    series = {c: np.where(b == low, 100.0, 50.0) for c, b in bins.items()}
    raw, same, share = same_weather(series, np.ones(10), bins, [low, high], ["P"], ["R"])
    assert raw > 1.5 and same == pytest.approx(1) and share == pytest.approx(1)


@pytest.fixture
def india(tmp_path):
    """19 cities, 2 steady stations each (plus a part-time one in Delhi), 45
    winter days; plain at 80% of Delhi's 200, others at 25%. Day 1 is missing
    in 5 cities, so it isn't a common day, and has an absurd value elsewhere."""
    dates = days("2025-11-01", 45)
    pm, st, wx = [], [], []
    for n, (city, g) in enumerate(GROUP_OF.items()):
        level = {"Delhi": 200, "Plain": 160}.get(g, 50)
        for s in (0, 1):
            st.append((f"{city}{s}", city))
            for i, d in enumerate(dates):
                if i == 0 and n >= 14:
                    continue
                wiggle = 1 + 0.2 * np.sin(i * 2.1) * (1 if g in ("Delhi", "Plain") else -1)
                pm.append((f"{city}{s}", d, 900 if i == 0 else level * wiggle, "OpenAQ"))
        wx += [(city, d, 200, 4, 0) for d in dates]
    st.append(("Delhi9", "Delhi"))
    pm += [("Delhi9", d, 5, "OpenAQ") for d in dates[1:10]]                     # under 75% of days: not in the panel
    pd.DataFrame(st, columns=["site_id", "city"]).to_csv(tmp_path / "india_stations.csv", index=False)
    pd.DataFrame(pm, columns=["site_id", "date", "pm25", "source"]).to_csv(tmp_path / "india_pm25_daily.csv", index=False)
    pd.DataFrame(wx, columns=["city", "date", "mixing_height_mean_m", "wind_speed_kmh", "rain_mm"]) \
        .to_csv(tmp_path / "india_weather_daily.csv", index=False)
    pd.DataFrame([(c, g, 20 + i, 75) for i, (c, g) in enumerate(GROUP_OF.items())],
                 columns=["city", "city_group", "latitude", "longitude"]).to_csv(tmp_path / "india_cities.csv", index=False)
    conn = sqlite3.connect(":memory:")
    load_india(conn, [tmp_path])
    yield conn
    conn.close()


def run(conn, name):
    return pd.read_sql_query((QUERIES / name).read_text(), conn)


def test_query_29_uses_the_panel_and_common_days(india):
    r = run(india, "29_india_winter.sql").set_index("city")
    assert len(r) == 19 and (r.n_days == 44).all()                              # day 1 is out
    assert r.n_stations["Delhi"] == 2
    assert r.vs_delhi["Patna"] == pytest.approx(0.8, abs=0.005)
    assert r.vs_delhi["Bengaluru"] == pytest.approx(0.25, abs=0.01)


def test_query_30_compares_within_weather_buckets(india):
    r = run(india, "30_india_same_weather.sql")
    assert len(r) == 1 and r.counts[0] == 1
    assert r.plain_cities[0] == 6 and r.rest_cities[0] == 10 and r.gap[0] > 2.5


def test_query_31_finds_cities_that_move_together_and_matches_python(india):
    r = run(india, "31_india_moves_together.sql").set_index("city")
    assert r.correlation["Patna"] == pytest.approx(1, abs=0.01)
    assert r.correlation["Bengaluru"] < -0.8
    d = pd.read_sql_query("SELECT * FROM india_city_days WHERE city IN ('Delhi','Bengaluru')", india) \
        .pivot(index="date", columns="city", values="pm25")
    py = correlation(anomalies(d.Delhi.to_numpy()), anomalies(d.Bengaluru.to_numpy()), np.ones(len(d)))
    assert r.correlation["Bengaluru"] == pytest.approx(py, abs=0.001)


def test_query_32_compares_each_city_with_its_own_other_months(india):
    r = run(india, "32_india_stubble_weeks.sql").set_index("city")
    assert r.n_days["Bengaluru"] == 14 and r.n_days["Delhi"] == 15              # to 15 Nov; Bengaluru lacks day 1
    assert r.excess_ratio["Bengaluru"] == pytest.approx(1, abs=0.1)             # steady level: nothing extra
    assert r.excess_ratio["Delhi"] > 1.2                                        # the absurd first day shows up
