from datetime import datetime, timezone

import pytest
import requests

from warehouse import load_raw as lr

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)


def test_clean_header_makes_bigquery_names_and_keeps_every_column():
    names = ["PM2.5 (µg/m³)", "AT (°C)", "RH (%)", "SR (W/mt2)", "PM2.5 (µg/m³)", "", "2nd"]
    assert lr.clean_header(names) == [
        "pm2_5_ug_m3", "at_degc", "rh_pct", "sr_w_mt2", "pm2_5_ug_m3_2", "col_5", "c_2nd"]


def test_read_csv_text_keeps_values_as_text_and_adds_provenance():
    text = '﻿StationId,PM2.5,Note\nDL001,232.36,"a, b"\nDL002,,\n\n'
    columns, rows = lr.read_csv_text(text, "station_day.csv", NOW)
    assert columns == ["stationid", "pm2_5", "note", "_source_file", "_loaded_at"]
    assert rows == [["DL001", "232.36", "a, b", "station_day.csv", NOW.isoformat()],
                    ["DL002", "", "", "station_day.csv", NOW.isoformat()]]


def test_read_csv_text_pads_short_rows_and_rejects_long_ones():
    _, rows = lr.read_csv_text("a,b,c\n1,2\n", "f.csv", NOW)
    assert rows[0][:3] == ["1", "2", ""]
    with pytest.raises(ValueError, match="more cells"):
        lr.read_csv_text("a,b\n1,2,3\n", "f.csv", NOW)


def test_recent_hourly_compares_ist_hours_with_utc_now():
    columns = ["station_id", "hour_start", "pm25", "_source_file", "_loaded_at"]
    rows = [["DL001", "2026-12-08T17:00:00+05:30", "1", "", ""],    # 11:30 UTC, 7 days + 30 min ago
            ["DL001", "2026-12-08T18:00:00+05:30", "2", "", ""],    # 12:30 UTC, inside
            ["DL001", "2026-12-15T17:00:00+05:30", "3", "", ""]]
    assert [r[2] for r in lr.recent_hourly(columns, rows, NOW)] == ["2", "3"]


RECORD = {"country": "India", "state": "Delhi", "city": "Delhi",
          "station": "Punjabi Bagh, Delhi - DPCC", "last_update": "15-12-2026 22:00:00",
          "latitude": "28.674045", "longitude": "77.131023", "pollutant_id": "PM2.5",
          "min_value": "73", "max_value": "410", "avg_value": "328"}


def test_datagov_rows_keeps_fields_in_order():
    columns, rows = lr.datagov_rows([RECORD], "api", NOW)
    assert columns[-2:] == ["_source_file", "_loaded_at"]
    assert rows == [["India", "Delhi", "Delhi", "Punjabi Bagh, Delhi - DPCC",
                     "15-12-2026 22:00:00", "28.674045", "77.131023", "PM2.5",
                     "73", "410", "328", "api", NOW.isoformat()]]


def test_datagov_rows_fails_if_the_feed_layout_changes():
    with pytest.raises(ValueError, match="avg_value"):
        lr.datagov_rows([{k: v for k, v in RECORD.items() if k != "avg_value"}], "api", NOW)


class Response:
    def __init__(self, body, status=200):
        self.body, self.status = body, status

    def raise_for_status(self):
        if self.status >= 400:
            raise requests.HTTPError(f"{self.status}")

    def json(self):
        return self.body


def test_fetch_datagov_pages_until_total_and_retries_errors():
    pages = [Response({}, 503),
             Response({"status": "ok", "total": 3, "records": [RECORD, RECORD]}),
             Response({"status": "ok", "total": 3, "records": [RECORD]})]
    offsets, waits = [], []

    def get(url, timeout, headers, params):
        assert "python-requests" not in headers["User-Agent"]    # data.gov.in stalls those
        offsets.append(params["offset"])
        return pages.pop(0)

    records = lr.fetch_datagov("key", get=get, sleep=waits.append)
    assert len(records) == 3
    assert offsets == [0, 0, 2]
    assert waits == [lr.RETRY_WAIT]


def test_fetch_datagov_errors_never_contain_the_key(capsys):
    def get(url, timeout, headers, params):
        raise requests.ConnectTimeout(
            f"Max retries exceeded with url: /resource/x?api-key={params['api-key']}&format=json")

    with pytest.raises(requests.RequestException) as caught:
        lr.fetch_datagov("SECRETKEY123", get=get, sleep=lambda s: None)
    assert "SECRETKEY123" not in str(caught.value)
    assert caught.value.__cause__ is None and caught.value.__suppress_context__
    assert "api-key=***" in str(caught.value)
    assert "SECRETKEY123" not in capsys.readouterr().out      # the retry messages


def test_fetch_datagov_treats_an_error_status_as_a_failure():
    bad = Response({"status": "error", "message": "Invalid key"})
    with pytest.raises(ValueError, match="Invalid key"):
        lr.fetch_datagov("key", get=lambda *a, **k: bad, sleep=lambda s: None)


def test_fetch_datagov_asks_for_all_india_unless_a_state_is_given():
    seen = []

    def get(url, timeout, headers, params):
        seen.append(params.get("filters[state]"))
        return Response({"status": "ok", "total": 1, "records": [RECORD]})

    lr.fetch_datagov("key", get=get, sleep=lambda s: None)
    lr.fetch_datagov("key", state="Delhi", get=get, sleep=lambda s: None)
    assert seen == [None, "Delhi"]


def test_an_incomplete_feed_is_asked_again_until_it_fills():
    answers, waits = [[1] * 156, [1] * 3976], []
    records, complete = lr.fetch_full_datagov("key", fetch=lambda k, s: answers.pop(0), sleep=waits.append)
    assert (len(records), complete, waits) == (3976, True, [lr.DATAGOV_REFILL_WAIT])


def test_a_feed_that_never_fills_returns_its_fullest_answer_as_incomplete():
    sizes = iter([156, 900, 0, 300, 200])
    records, complete = lr.fetch_full_datagov("key", fetch=lambda k, s: [1] * next(sizes), sleep=lambda s: None)
    assert (len(records), complete) == (900, False)


def test_one_state_needs_fewer_rows():
    records, complete = lr.fetch_full_datagov("key", "Delhi", fetch=lambda k, s: [1] * 413, sleep=lambda s: None)
    assert complete


def test_an_incomplete_snapshot_is_saved_and_then_fails(monkeypatch):
    import pytest
    saved = []
    monkeypatch.setenv("DATAGOV_API_KEY", "key")
    monkeypatch.setattr(lr, "fetch_full_datagov", lambda key, state: ([RECORD], False))
    monkeypatch.setattr(lr, "load", lambda c, d, t, columns, rows, append: saved.append(len(rows)))
    with pytest.raises(SystemExit, match="INCOMPLETE"):
        lr.datagov(None, "aqi_raw", NOW)
    assert saved == [1]


def test_an_expired_token_is_renewed_from_gcloud():
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        return type("Out", (), {"stdout": "new-token\n"})()

    creds = lr.token_credentials("old-token", "/bin/gcloud", run=run)
    assert creds.token == "old-token" and creds.valid
    creds.refresh(None)
    assert creds.token == "new-token"
    assert calls == [["/bin/gcloud", "auth", "print-access-token"]]


def test_without_gcloud_an_expired_token_says_why():
    import pytest
    creds = lr.token_credentials("old-token", None)
    with pytest.raises(RuntimeError, match="gcloud"):
        creds.refresh(None)
