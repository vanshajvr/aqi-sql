"""Tests for the ring coverage check (ring_coverage.py): no network."""
import pandas as pd

from ring_coverage import good_ring_days, panel_days, ring_members, town_of


def test_town_comes_from_the_station_name():
    assert town_of("Talkatora, Lucknow - CPCB") == "lucknow"
    assert town_of("Sector 11, Phase 2, Panipat - HSPCB") == "panipat"


def test_ring_leaves_out_the_city_itself_far_towns_and_other_study_cities():
    study = {"A": (26.0, 80.0), "B": (27.0, 80.0)}                 # 111 km apart
    sites = [{"site": "centre", "at": (26.1, 80.0)}, {"site": "town", "at": (25.0, 80.0)},
             {"site": "in B", "at": (27.1, 80.0)}, {"site": "far", "at": (22.0, 80.0)}]
    assert [s["site"] for s in ring_members(sites, "A", 250, study=study)] == ["town"]


def days(site, town, n):
    return [(site, town, d) for d in pd.date_range("2025-11-01", periods=n).strftime("%Y-%m-%d")]


def test_panel_drops_stations_that_report_too_rarely():
    d = pd.DataFrame(days("s1", "x", 100) + days("s2", "y", 75) + days("s3", "z", 74), columns=["site", "town", "date"])
    assert set(panel_days(d).site) == {"s1", "s2"}


def test_ring_day_needs_three_stations_from_two_towns():
    one_town = pd.DataFrame(days("s1", "x", 5) + days("s2", "x", 5) + days("s3", "x", 5), columns=["site", "town", "date"])
    assert good_ring_days(one_town) == set()
    two_towns = pd.DataFrame(days("s1", "x", 5) + days("s2", "x", 5) + days("s3", "y", 4), columns=["site", "town", "date"])
    assert len(good_ring_days(two_towns)) == 4
