"""The rules of the AQI checks (analysis_plans/aqi_check*_preregistration.md)."""
import pandas as pd

import check_aqi as c


def test_cpcb_gives_an_aqi_only_with_three_pollutants_and_a_pm():
    assert c.official({"pm25": 80, "co": 90}) == (None, None)
    assert c.official({"no2": 80, "co": 90, "o3": 10}) == (None, None)
    assert c.official({"pm25": 80, "co": 90, "o3": 10}) == (90, "co")


def test_averages_need_enough_hours():
    assert c.average("pm25", {h: 10 for h in range(15)}) is None
    assert c.average("pm25", {h: 10 for h in range(16)}) == 10


def test_ozone_by_highest_eight_hours_or_whole_day():
    hours = {h: 100 if h >= 16 else 10 for h in range(24)}
    assert c.average("o3", hours) == 100
    assert c.average("o3", hours, eight_hour=False) == 40


def test_units_follow_prepare_openaq():
    assert c.to_unit("co", 900, "µg/m³") == 0.9
    assert c.to_unit("co", 0.9, "ppb") == 0.9
    assert c.to_unit("o3", 0.05, "ppm") is None
    assert c.to_unit("pm25", 1200, "µg/m³") is None
    assert c.to_unit("no2", 0, "µg/m³") is None


def test_verdict_needs_both_marks_and_enough_stations():
    assert c.verdict(27, 3, 30, 25) == "PASS"
    assert c.verdict(26, 3, 30, 25) == "FAIL"
    assert c.verdict(30, 11, 30, 25) == "FAIL"
    assert c.verdict(24, 0, 24, 25) == "not enough stations"


def test_the_feed_time_is_read_as_indian_time():
    feed = pd.DataFrame({"last_update": ["16-12-2026 23:00:00"] * 2})
    assert c.feed_end(feed) == pd.Timestamp("2026-12-16 17:30", tz="UTC")
