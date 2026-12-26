"""The India Map feed: the parts that don't touch the network."""
import json
from datetime import datetime, timedelta, timezone

import pytest
import requests

import build_map_data as m

NOW = datetime(2026, 12, 15, 8, 40, tzinfo=timezone.utc)          # 14:10 IST
SQUARE = {"features": [{"geometry": {"type": "Polygon", "coordinates": [[[70, 10], [73, 10], [73, 13], [70, 13], [70, 10]]]}}]}


def test_steps_are_three_hourly_ist_and_reach_both_ways():
    at = m.steps(NOW)
    assert [t.hour % 3 for t in at] == [0] * 33
    assert at[16].isoformat() == "2026-12-15T12:00:00+05:30"
    assert at[-1] - at[0] == timedelta(hours=96)


def test_grid_covers_the_shape_plus_one_ring_only():
    nx, _, cells = m.grid_cells(SQUARE, 1.0)
    lons = {m.LON[0] + c % nx for c in cells}
    assert {70, 71, 72, 73} <= lons and min(lons) >= 68 and max(lons) <= 75


def test_every_state_has_a_shape_and_grid_points():
    geo = json.loads(m.STATES.read_text())
    assert len(geo["features"]) == 36
    assert all(f["geometry"] and f["geometry"]["coordinates"] for f in geo["features"])
    nx, _, cells = m.grid_cells(geo, m.PM_GRID)
    assert len(cells) < 2000                                        # each point is an API call
    grid = {"size": m.PM_GRID, "nx": nx, "cells": cells}
    for lat, lon in m.CITIES.values():
        assert m.value_at(grid, [7] * len(cells), lat, lon) == pytest.approx(7)


def test_step_mean_uses_the_three_hours_up_to_the_step():
    at = [m.steps(NOW)[16]]
    times = [f"2026-12-15T{h:02d}:00" for h in range(9, 14)]
    assert m.step_means(times, [100, 1, 2, 3, 100], at) == [2]
    assert m.step_means(times, [100, None, 2, 4, 100], at) == [3]
    assert m.step_means([], [], at) == [None]


def test_wind_blows_away_from_where_it_comes_from():
    u, v = m.wind_parts([10, 10, None], [270, 0, 90])               # westerly, northerly, missing
    assert u[0] == pytest.approx(10) and v[0] == pytest.approx(0, abs=1e-9)
    assert v[1] == pytest.approx(-10) and (u[2], v[2]) == (None, None)


def test_station_steps_drop_bad_values_and_leave_the_future_empty():
    at = m.steps(NOW)
    noon = at[16]
    hours = [(noon, 50), (noon - timedelta(hours=1), 70), (noon - timedelta(hours=2), -5), (noon - timedelta(hours=3), 900)]
    v = m.station_steps(hours, at, NOW)
    assert v[16] == 60 and v[15] == 900 and v[17:] == [None] * 16


@pytest.mark.parametrize("name, city", [
    ("Lalbagh, Lucknow - CPCB", "Lucknow"), ("Sector 8, Dwarka, Delhi - DPCC", "Delhi"), ("US Embassy", None)])
def test_city_of(name, city):
    assert m.city_of(name) == city


def test_value_at_blends_and_ignores_missing_corners():
    grid = {"size": 1.0, "nx": 30, "cells": [0, 1, 30, 31]}
    assert m.value_at(grid, [0, 10, 0, 10], 7.0, 68.25) == pytest.approx(2.5)
    assert m.value_at(grid, [None, 10, None, 10], 7.0, 68.25) == pytest.approx(10)
    assert m.value_at(grid, [1, 1, 1, 1], 30.0, 90.0) is None


def test_city_table_is_the_median_station_over_the_last_day(monkeypatch):
    monkeypatch.setattr(m, "CITIES", {"X": (7.0, 68.5)})
    at = m.steps(NOW)
    grid = {"size": 1.0, "nx": 30, "cells": [0, 1, 30, 31]}
    pm = [[20] * 4] * len(at)
    past = lambda v: [v if t <= NOW else None for t in at]           # noqa: E731
    sparse = [None] * len(at)
    sparse[16] = 999
    rows = [{"name": f"S{i}, X - CPCB", "v": v} for i, v in enumerate([past(30), past(40), past(80), sparse])]
    assert m.city_table(rows, grid, pm, at, NOW) == [
        {"city": "X", "lat": 7.0, "lon": 68.5, "stations": 3, "monitors": 40, "model": 20}]


def test_grids_are_reused_then_refreshed_and_kept_if_the_refresh_fails(tmp_path, monkeypatch):
    cache = tmp_path / "model.json"
    old = {"fetched": (NOW - timedelta(hours=4)).isoformat(), "times": [(NOW + timedelta(hours=40)).isoformat()]}
    cache.write_text(json.dumps(old))
    monkeypatch.setattr(m, "fetch_model", lambda now: "new")
    assert m.model_for(NOW, cache) == old
    later = NOW + timedelta(hours=10)
    assert m.model_for(later, cache) == "new"

    def down(now):
        raise requests.ConnectionError
    monkeypatch.setattr(m, "fetch_model", down)
    assert m.model_for(later, cache) == old
    with pytest.raises(requests.ConnectionError):                    # too old to show today
        m.model_for(NOW + timedelta(hours=41), cache)


def test_a_slow_grid_fetch_gives_up_at_its_deadline(monkeypatch):
    calls = []
    monkeypatch.setattr(m.time, "sleep", lambda s: None)
    monkeypatch.setattr(m.requests, "get", lambda *a, **k: calls.append(1))
    with pytest.raises(requests.Timeout):
        m.fetch_grid(m.CAMS, 0.5, list(range(250)), 60, ["pm2_5"], m.time.monotonic() - 1)
    assert calls == []


def test_a_rate_limited_grid_request_waits_and_tries_again(monkeypatch):
    class Reply:
        def __init__(self, code):
            self.status_code = code

        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.HTTPError(response=self)

        def json(self):
            return [{"hourly": {"time": [], "pm2_5": []}}] * 2
    replies, waits = [Reply(429), Reply(200)], []
    monkeypatch.setattr(m.requests, "get", lambda *a, **k: replies.pop(0))
    monkeypatch.setattr(m.time, "sleep", waits.append)
    assert len(m.fetch_grid(m.CAMS, 0.5, [0, 1], 60, ["pm2_5"], m.time.monotonic() + 60)) == 2
    assert waits == [m.LIMIT_WAIT, m.BATCH_WAIT]


def test_comparison_rows_pair_each_reading_with_the_model_there():
    at = m.steps(NOW)[:2]
    grid = {"size": 1.0, "nx": 30, "cells": [0, 1, 30, 31]}
    stations = [{"id": 7, "name": "A, X - CPCB", "lat": 7.0, "lon": 68.5, "v": [40, None]},
                {"id": 8, "name": "Far", "lat": 30.0, "lon": 90.0, "v": [None, 55]}]
    rows = m.comparison_rows(stations, grid, [[10, 20, 10, 20], [0, 0, 0, 0]], at, "2026-12-15T13:20:39+00:00")
    assert rows == [
        {"step_end": "2026-12-13T12:00", "location_id": "7", "monitor_pm25": 40, "model_pm25": 15.0, "model_run": "2026-12-15T13:20Z"},
        {"step_end": "2026-12-13T15:00", "location_id": "8", "monitor_pm25": 55, "model_pm25": "", "model_run": "2026-12-15T13:20Z"}]


def test_saved_comparison_merges_by_day_newer_rows_win_and_stations_are_listed_once(tmp_path):
    import csv

    def row(step, loc, v):
        return {"step_end": step, "location_id": loc, "monitor_pm25": v, "model_pm25": 9, "model_run": "r"}
    st = [{"id": 1, "name": "A, X - CPCB", "lat": 1, "lon": 2}, {"id": 2, "name": "B", "lat": 3, "lon": 4}]
    m.save_comparison(tmp_path, [row("2026-12-31T21:00", "1", 50), row("2026-12-31T21:00", "2", 60)], st)
    m.save_comparison(tmp_path, [row("2026-12-31T21:00", "1", 70), row("2027-01-01T00:00", "1", 80)], st[:1])
    read = lambda name: list(csv.DictReader(open(tmp_path / "model_vs_monitors" / name)))   # noqa: E731
    assert [(r["location_id"], r["monitor_pm25"]) for r in read("2026-12-31.csv")] == [("1", "70"), ("2", "60")]
    assert [r["monitor_pm25"] for r in read("2027-01-01.csv")] == ["80"]
    assert [(r["location_id"], r["city"]) for r in read("stations.csv")] == [("1", "X"), ("2", "")]


def test_known_wrong_coordinates_are_corrected():
    loc = {"id": 7292, "coordinates": {"latitude": 22.4312, "longitude": 75.5208}}
    assert m.place_of(loc) == (22.717, 75.869)
    assert m.place_of({"id": 1, "coordinates": {"latitude": 28.61234, "longitude": 77.2049}}) == (28.612, 77.205)


def test_state_of_finds_the_polygon():
    shapes = {"features": [{"properties": {"name": "Square"},
                            "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [2, 0], [2, 2], [0, 2], [0, 0]]]}}]}
    assert m.state_of(1, 1, shapes) == "Square"
    assert m.state_of(3, 1, shapes) is None


def test_the_map_alert_matches_the_tested_rule():
    import india_alert
    assert m.PLAIN_STATES == india_alert.PLAIN_STATES
    assert (m.ALERT_T, m.ALERT_H, m.ALERT_RAIN) == (*india_alert.chosen_from_plan(india_alert.PLAN.read_text())["Rest"],
                                                    india_alert.RAIN_BELOW)
    rest = [c for c, st in india_alert.TEST_STATES.items() if india_alert.region(st) == "Rest"]
    assert sorted(m.ALERT_CITIES) == sorted(rest)


def _alert_setup(lid, rain, readings):
    ist = m.IST
    now = datetime(2026, 12, 20, 18, 0, tzinfo=ist)
    at = m.steps(now)
    wx = {"size": 1.0, "nx": 40, "ny": 40, "cells": list(range(1600)),
          "lid": [[lid] * 1600 for _ in at], "rain": [[rain / 8] * 1600 for _ in at]}
    stations = [{"name": f"S{i}, Kolkata - WBPCB", "v": [v] * len(at)} for i, v in enumerate(readings)]
    return [r for r in m.alert_calls(stations, wx, at, now) if r["city"] == "Kolkata"][0]


def test_alert_calls_follow_the_rule():
    row = _alert_setup(lid=600, rain=0.4, readings=[80, 90])
    assert (row["for_date"], row["today_pm25"], row["monitors"], row["alert"]) == ("2026-12-21", 85, 2, 1)
    assert _alert_setup(lid=1200, rain=0, readings=[80, 90])["alert"] == 0
    assert _alert_setup(lid=600, rain=1.6, readings=[80, 90])["alert"] == 0
    assert _alert_setup(lid=600, rain=0, readings=[60, 70])["alert"] == 0


def test_no_call_without_two_monitors_or_rain_in_the_forecast():
    assert _alert_setup(lid=600, rain=0, readings=[90])["alert"] == ""
    now = datetime(2026, 12, 20, 18, 0, tzinfo=m.IST)
    at = m.steps(now)
    assert m.tomorrow_weather({"lid": []}, m.tomorrow_steps(at, now), 22.5, 88.3) is None


def test_tomorrow_is_eight_steps_of_the_next_ist_day():
    now = datetime(2026, 12, 20, 23, 30, tzinfo=m.IST)
    at = m.steps(now)
    ks = m.tomorrow_steps(at, now)
    assert [at[k].strftime("%d %H") for k in (ks[0], ks[-1])] == ["21 03", "22 00"]
