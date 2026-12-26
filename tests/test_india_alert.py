"""The India alert test's rules (analysis_plans/india_alert_preregistration.md)."""
import pandas as pd

import india_alert as a


def days(rows):
    return pd.DataFrame(rows, columns=["city", "date", "pm25"])


def weather(city, dates, mix=400, rain=0):
    return pd.DataFrame({"city": city, "date": dates, "mixing_height_mean_m": mix, "rain_mm": rain})


def test_regions_follow_the_plan():
    assert a.region("Uttar Pradesh") == "Plain" and a.region("Haryana") == "Plain"
    assert a.region("West Bengal") == "Rest" and a.region("Delhi") == "Rest"


def test_city_days_need_enough_stations():
    s = pd.DataFrame({"city": ["X", "X", "Y"], "date": ["d", "d", "d"], "pm25": [100, 140, 50]})
    assert a.city_days(s, 2).to_dict("records") == [{"city": "X", "date": "d", "pm25": 120.0}]
    assert len(a.city_days(s, 1)) == 2


def test_pairs_need_consecutive_days_and_tomorrows_weather():
    d = days([("X", "2019-01-01", 80), ("X", "2019-01-02", 130), ("X", "2019-01-04", 150), ("X", "2019-01-05", 60)])
    w = weather("X", ["2019-01-02", "2019-01-05"])
    p = a.pairs(d, w)
    assert p.date.tolist() == ["2019-01-01", "2019-01-04"]
    assert p.onset.tolist() == [True, False] and p.bad.tolist() == [True, False]


def test_a_pair_without_tomorrows_mixing_height_is_left_out():
    d = days([("X", "2019-01-01", 80), ("X", "2019-01-02", 130)])
    assert a.pairs(d, weather("X", ["2019-01-02"], mix=None)).empty


def test_scores_count_onsets_warned_and_false_alerts():
    p = pd.DataFrame({"onset": [True, True, False, False], "bad": [True, True, True, False]})
    s = a.score(p, pd.Series([True, False, True, True]))
    assert (s["onsets"], s["onsets_warned"], s["onset_recall"]) == (2, 1, 0.5)
    assert s["false_per_30"] == 7.5


def test_tuning_takes_best_recall_within_the_false_alert_limit():
    rows = []
    for i in range(30):          # 30 onsets warned by H >= 700 only, all with today 80
        rows.append({"pm25": 80, "mix_tomorrow": 600, "rain_tomorrow": 0, "onset": True, "bad": True, "month": 1})
    for i in range(300):         # quiet days, never alerted by T >= 60
        rows.append({"pm25": 30, "mix_tomorrow": 400, "rain_tomorrow": 0, "onset": False, "bad": False, "month": 6})
    grid, best = a.tune(pd.DataFrame(rows))
    assert best == (75, 700)     # T 60 and 75 tie on everything else; the higher T wins
    assert len(grid) == 20


def test_verdict_needs_enough_onsets_and_all_checks():
    good = {"onsets": 25, "onsets_warned": 15, "onset_recall": 0.6, "false_per_30": 3}
    worse = {"onsets_warned": 10, "false_per_30": 2}
    assert a.verdict(good, [worse, worse]) == "PASS"
    assert a.verdict({**good, "onsets": 19}, [worse]) == "not enough onsets"
    assert a.verdict(good, [worse, {"onsets_warned": 15, "false_per_30": 4}]) == "FAIL"
    assert a.verdict(good, [worse, {"onsets_warned": 20, "false_per_30": 4.3}]) == "PASS"   # over the limit: not a bar
    assert a.verdict({**good, "false_per_30": 4.1}, [worse]) == "FAIL"


def test_thresholds_are_read_from_the_plan():
    text = "## Chosen thresholds\n\n- **Plain:** T = 90 µg/m³, H = 700 m.\n- **Rest:** none met the limit.\n"
    assert a.chosen_from_plan(text) == {"Plain": (90, 700), "Rest": None}
    assert a.chosen_from_plan("nothing yet") == {}


def test_the_plan_holds_both_regions_thresholds():
    assert a.chosen_from_plan(a.PLAN.read_text()) == {"Plain": (90, 1000), "Rest": (75, 1000)}
