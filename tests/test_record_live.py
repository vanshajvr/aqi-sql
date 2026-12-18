"""Tests for the live-data recorder (record_live.py): no network."""
import csv
from datetime import date, datetime, timedelta, timezone

import pytest
import requests

import record_live
from record_live import (ALERT_FIELDS, alert_row, merge_month, pm25_series, read_month, save_alert,
                         target_date, to_rows, with_retries, write_month)

SENSORS = {11: ("S1", 1, "pm25"), 12: ("S1", 1, "co"), 21: ("S2", 2, "pm25"), 22: ("S2", 3, "pm25")}


def hour(start, value):
    return {"value": value, "period": {"datetimeFrom": {"local": start}}}


def test_to_rows_goes_wide_and_drops_bad_values():
    rows = to_rows(SENSORS, [
        (11, [hour("2026-11-09T10:00:00+05:30", 210.456), hour("2026-11-09T11:00:00+05:30", -1)]),
        (12, [hour("2026-11-09T10:00:00+05:30", 1.2), hour("2026-11-09T11:00:00+05:30", None)]),
    ])
    assert rows == {("S1", "2026-11-09T10:00:00+05:30"): {"pm25": 210.46, "co": 1.2}}


def test_two_sensors_for_one_pollutant_lower_id_wins_regardless_of_order():
    a = (21, [hour("2026-11-09T10:00:00+05:30", 100)])
    b = (22, [hour("2026-11-09T10:00:00+05:30", 300), hour("2026-11-09T11:00:00+05:30", 310)])
    for responses in ([a, b], [b, a]):
        rows = to_rows(SENSORS, responses)
        assert rows[("S2", "2026-11-09T10:00:00+05:30")]["pm25"] == 100
        assert rows[("S2", "2026-11-09T11:00:00+05:30")]["pm25"] == 310   # gap filled by the other sensor


def test_merge_keeps_old_hours_and_lets_new_values_win(tmp_path):
    path = tmp_path / "2026-11.csv"
    write_month(path, {("S1", "2026-11-01T00:00:00+05:30"): {"pm25": 90.0, "co": 1.0}})
    merged = merge_month(read_month(path), {("S1", "2026-11-01T00:00:00+05:30"): {"pm25": 95.0},
                                            ("S1", "2026-11-01T01:00:00+05:30"): {"pm25": 99.0}})
    write_month(path, merged)
    back = read_month(path)
    assert back[("S1", "2026-11-01T00:00:00+05:30")] == {"pm25": 95.0, "co": 1.0}   # revised, co kept
    assert back[("S1", "2026-11-01T01:00:00+05:30")] == {"pm25": 99.0}


def test_pm25_series_uses_hour_end():
    series = pm25_series({("S1", "2026-11-09T23:00:00+05:30"): {"pm25": 200.0, "co": 2.0},
                          ("S2", "2026-11-09T23:00:00+05:30"): {"co": 2.0}})
    assert list(series) == ["S1"]
    assert series["S1"][0][0] == datetime.fromisoformat("2026-11-10T00:00:00+05:30")


def forecast(day, height, rain):
    return {"hourly": {"time": [f"{day}T{h:02d}:00" for h in range(24)],
                       "boundary_layer_height": [height] * 24, "precipitation": [0] * 24},
            "daily": {"time": [day], "precipitation_sum": [rain],
                      "wind_direction_10m_dominant": [300], "wind_speed_10m_max": [6.0]}}


DAY = {"end": "2026-11-10T18:00:00+05:30", "n_stations": 33, "pm25_24h_mean": 231.0, "pm25_24h_median": 238.9}
EVENING = datetime(2026, 11, 10, 15, 0, tzinfo=timezone.utc)      # 20:30 IST


def test_alert_row_records_the_call_and_its_inputs():
    row = alert_row(date(2026, 11, 10), EVENING, DAY, forecast("2026-11-11", 300, 0.0))
    assert set(row) == set(ALERT_FIELDS)
    assert row["for_date"] == "2026-11-11" and row["alert"] == 1 and row["smoke_context"] == 1
    assert row["mixing_height_m"] == 300 and row["readings_lag_hours"] == 2.5 and row["note"] == ""
    assert row["forecast_lead_hours"] == 3.5


def test_a_late_run_after_midnight_still_predicts_the_day_after_the_readings():
    late = datetime(2026, 11, 10, 20, 30, tzinfo=timezone.utc)     # 02:00 IST on the 11th
    day = dict(DAY, end="2026-11-11T00:00:00+05:30")              # readings cover the 10th
    row = alert_row(date(2026, 11, 11), late, day, forecast("2026-11-11", 300, 0.0))
    assert row["for_date"] == "2026-11-11" and row["forecast_lead_hours"] == -2.0
    assert target_date(date(2026, 11, 11), None) == date(2026, 11, 12)


def test_alert_row_with_missing_inputs_still_logs():
    row = alert_row(date(2026, 11, 10), EVENING, None, None)
    assert row["alert"] == "" and row["note"] == "no 24-hour PM2.5; no forecast"


NO_FILE = record_live.ROOT / "no-such-file.csv"


def call(when, end, height=300):
    """A call for 11 Nov 2026 made at `when` (UTC), from readings ending at `end` (IST)."""
    fc = forecast("2026-11-11", height, 0.0) if height else None
    return alert_row(date(2026, 11, 10), when, dict(DAY, end=end), fc)


def saved(folder):
    with open(folder / "alert_log.csv") as f:
        return list(csv.DictReader(f))


EARLY = call(EVENING - timedelta(hours=10), "2026-11-10T09:00:00+05:30")
LATE = call(EVENING, "2026-11-10T18:00:00+05:30", height=900)
SAME_DAY = call(EVENING + timedelta(hours=6), "2026-11-11T00:00:00+05:30")
SAME_DAY_LATER = call(EVENING + timedelta(hours=9), "2026-11-11T00:00:00+05:30")
INCOMPLETE = call(EVENING + timedelta(hours=1), "2026-11-10T19:00:00+05:30", height=None)


@pytest.mark.parametrize("calls, kept", [
    ([EARLY, LATE], LATE),                    # the last call before the day began
    ([LATE, SAME_DAY], LATE),                 # a same-day call never replaces an advance one
    ([EARLY, SAME_DAY, LATE], LATE),          # whatever order they arrive in
    ([SAME_DAY, SAME_DAY_LATER], SAME_DAY),   # no advance call: the earliest of the day
    ([LATE, INCOMPLETE], LATE),               # nor does one with missing inputs
    ([INCOMPLETE, SAME_DAY], SAME_DAY),
])
def test_the_best_call_for_a_day_is_kept(tmp_path, calls, kept):
    for c in calls:
        assert c["for_date"] == "2026-11-11"
        save_alert(tmp_path, c, restored=NO_FILE)
    rows = saved(tmp_path)
    assert len(rows) == 1 and rows[0]["recorded_at_utc"] == kept["recorded_at_utc"]


def test_restored_advance_calls_replace_the_same_day_ones(tmp_path):
    """The two December calls an earlier version overwrote come back, and stay."""
    when = datetime(2026, 12, 11, 2, 46, tzinfo=timezone.utc)
    same_day = alert_row(date(2026, 12, 11), when, dict(DAY, end="2026-12-11T00:00:00+05:30"),
                         forecast("2026-12-11", 300, 0.0))
    for _ in range(2):
        save_alert(tmp_path, same_day)
    rows = {r["for_date"]: r for r in saved(tmp_path)}
    assert rows["2026-12-11"]["recorded_at_utc"] == "2026-12-10T00:14:25Z"
    assert rows["2026-12-14"]["recorded_at_utc"] == "2026-12-13T01:22:21Z"


def http_error(code):
    resp = requests.Response()
    resp.status_code = code
    return requests.HTTPError(response=resp)


def failing(errors, result="ok"):
    left = list(errors)

    def fetch():
        if left:
            raise left.pop(0)
        return result
    return fetch


def test_retries_server_errors_but_not_bad_requests():
    waits = []
    assert with_retries(failing([http_error(500), requests.ConnectionError()]), sleep=waits.append) == "ok"
    assert len(waits) == 2
    with pytest.raises(requests.HTTPError):
        with_retries(failing([http_error(401)]), sleep=waits.append)
    assert len(waits) == 2                                     # no wait: raised at once
    with pytest.raises(requests.HTTPError):
        with_retries(failing([http_error(500)] * 3), sleep=waits.append)


def test_a_failing_sensor_is_skipped_but_a_bad_key_or_total_outage_stops_the_run(monkeypatch):
    monkeypatch.setattr(record_live, "RETRY_WAIT_SECONDS", 0)
    bad = {"/sensors/12/hours": http_error(500)}

    def get(path, key, params):
        if path in bad:
            raise bad[path]
        return ["row"]
    monkeypatch.setattr(record_live, "_get", get)
    assert [sid for sid, _ in record_live.fetch_hours(SENSORS, "k", EVENING)] == [11, 21, 22]
    bad.update({f"/sensors/{i}/hours": http_error(500) for i in SENSORS})
    with pytest.raises(SystemExit):
        record_live.fetch_hours(SENSORS, "k", EVENING)
    bad["/sensors/11/hours"] = http_error(401)
    with pytest.raises(requests.HTTPError):
        record_live.fetch_hours(SENSORS, "k", EVENING)


def test_saved_readings_hold_the_pages_three_answers():
    from api.tomorrow import evaluate
    from record_live import saved_readings
    now = datetime(2026, 12, 17, 20, 0, tzinfo=timezone.utc)         # already 18 December in Delhi
    hours = [f"2026-12-19T{h:02d}:00" for h in range(24)]
    forecast = {"hourly": {"time": hours, "boundary_layer_height": [300] * 24, "precipitation": [0] * 24},
                "daily": {"time": ["2026-12-19"], "precipitation_sum": [0], "wind_direction_10m_dominant": [90],
                          "wind_speed_10m_max": [5]}}
    day = {"pm25_24h_mean": 180, "end": "2026-12-18T01:00:00+05:30"}
    saved = saved_readings({"stations": []}, day, forecast, now)
    assert saved["day"] is day and saved["latest"] == {"stations": []}
    assert saved["tomorrow"]["date"] == "2026-12-19" and saved["tomorrow"]["alert"]
    assert saved_readings({}, day, None, now)["tomorrow"] is None     # no forecast: no alert card


def test_load_stations_matches_the_api_shape():
    from record_live import load_stations
    stations = load_stations()
    assert len(stations) >= 37
    assert set(stations["DL001"]) == {"station_id", "station_name", "latitude", "longitude"}
    assert isinstance(stations["DL001"]["latitude"], float)
