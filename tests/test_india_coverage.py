"""Tests for the India coverage check (india_coverage.py): no network."""
import pandas as pd

from india_coverage import coverage, group_sites, in_city, to_hours


def test_city_names_decide_membership():
    assert in_city("Lalbagh, Lucknow - CPCB", ["Lucknow"])
    assert in_city("Lalbagh", ["Lucknow"])                              # old entries carry no city
    assert not in_city("Airoli, Navi Mumbai - MPCB", ["Mumbai"])


def test_old_and_new_entries_merge_but_two_agencies_dont():
    def loc(i, name, lat):
        return {"id": i, "name": name, "at": (lat, 80.0)}
    site = group_sites([loc(1, "Central School, Lucknow - CPCB", 26.80), loc(2, "Central School, Lucknow - CPCB", 26.85),
                        loc(3, "Manali, Chennai - CPCB", 13.160), loc(4, "Manali Village, Chennai - TNPCB", 13.161)])
    assert site[1] == site[2]
    assert site[3] != site[4]


def test_half_hourly_months_are_halved():
    d = pd.DataFrame({"sensor_id": [1, 1, 1, 2], "date": ["2021-11-01", "2021-11-02", "2025-11-01", "2021-11-01"],
                      "hours": [48, 20, 20, 20]})
    assert to_hours(d).tolist() == [24, 10, 20, 20]


def test_coverage_needs_two_stations_and_counts_missing_days():
    span = pd.date_range("2018-11-01", "2019-02-28").strftime("%Y-%m-%d")
    rows = [("Delhi", s, d) for d in span[:60] for s in ("A", "B")] + [("Delhi", "A", d) for d in span[60:90]]
    cov = coverage(pd.DataFrame(rows, columns=["city", "site", "date"]), "2019-02-28")
    r = cov[(cov.city == "Delhi") & (cov.winter == "2018-19")].iloc[0]
    assert (r.days, r.pct_days_enough, r.pct_days_any) == (120, 50, 75)
