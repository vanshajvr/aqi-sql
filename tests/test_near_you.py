"""The calculation half of static/near_you.js, run in Node (skipped without it)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "static" / "near_you.js"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs Node")


def js(expression, data=None):
    code = (f"const N = require({json.dumps(str(SCRIPT))});"
            "const data = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
            f"console.log(JSON.stringify({expression}))")
    out = subprocess.run(["node", "-e", code], input=json.dumps(data), capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def station(name, lat, lon, v):
    return {"id": 1, "name": name, "lat": lat, "lon": lon, "v": v}


@pytest.fixture
def data():
    # Ten 3-hour steps, the last two in the future when the file was built.
    # A 2x2 model grid whose corners are 10, 20, 30, 40 at every past step.
    times = [f"2026-12-17T{h:02d}:00:00+05:30" for h in range(0, 24, 3)] + [
        "2026-12-18T00:00:00+05:30", "2026-12-18T03:00:00+05:30"]
    full = [100.0] * 8 + [None, None]
    return {
        "generated": "2026-12-17T16:00:00+00:00",            # 21:30 IST
        "times": times, "origin": [77.0, 28.0],
        "pm": {"size": 1.0, "nx": 2, "ny": 2, "cells": [0, 1, 2, 3], "pm25": [[10, 20, 30, 40]] * 8 + [[999] * 4] * 2},
        "wx": {"size": 1.0, "nx": 2, "ny": 2, "cells": [0, 1, 2, 3],
               # blowing towards the south-east, so a north-westerly
               "u": [[3] * 4] * 8 + [[99] * 4] * 2, "v": [[-3] * 4] * 8 + [[99] * 4] * 2,
               "lid": [[100] * 4] * 4 + [[700] * 4] * 4 + [[9999] * 4] * 2},
        "stations": [
            station("A, Agra - CPCB", 28.0, 77.0, full),
            station("B, Agra - UPPCB", 28.1, 77.0, [None] * 2 + [200.0] * 6 + [None] * 2),
            station("C, Agra - UPPCB", 28.2, 77.0, [None] * 3 + [900.0] * 5 + [None] * 2),
            station("D, New Delhi - DPCC", 28.9, 77.9, [300.0] * 8 + [None] * 2),
            station("E, Quiet - CPCB", 28.5, 77.5, [None] * 10),
        ],
    }


def test_names():
    assert js("['Sector - 62, Noida, UP - IMD', 'Corporation Ground, Thrissur- Kerala PCB', 'Haldia - WBSPCB',"
              " 'RK Puram, New Delhi - DPCC'].map((n) => [N.townOf(n), N.site(n)])") == [
        ["Noida", "Sector - 62"], ["Thrissur", "Corporation Ground"], ["Haldia", "Haldia"], ["Delhi", "RK Puram"]]


def test_towns_sharing_a_name_are_kept_apart():
    assert js("['Gurdeo Nagar, Aurangabad - BSPCB', 'MIDC Chilkalthana, Aurangabad - MPCB'].map(N.townOf)") == [
        "Aurangabad (Bihar)", "Aurangabad"]


def test_distance():
    assert js("N.km(28.6139, 77.2090, 19.0760, 72.8777)") == pytest.approx(1148, abs=5)    # Delhi to Mumbai


def test_24_hours_stop_at_the_last_finished_step(data):
    assert js("N.lastDay(data)", data) == list(range(8))


def test_late_monitors_move_the_24_hours_back(data):
    # OpenAQ late: every monitor stops two steps early, so the day ends where they do
    for st in data["stations"]:
        st["v"] = [None, None] + st["v"][:6] + [None, None] if st["v"][0] is not None else st["v"]
        st["v"][6:8] = [None, None]
    assert js("N.lastDay(data)", data) == list(range(6))


def test_monitors_too_late_for_the_file_fall_back_to_the_latest_day(data):
    # Readings stop after the third step, so under 18 hours of them are in the file:
    # the latest 24 hours are used, and the model covers them
    for st in data["stations"]:
        st["v"] = st["v"][:3] + [None] * 7
    assert js("N.lastDay(data)", data) == list(range(8))
    assert js("N.near(data, 28.5, 77.5).kind", data) == "model"


def test_one_late_monitor_doesnt_move_the_day(data):
    data["stations"][0]["v"][7] = None
    assert js("N.lastDay(data)", data) == list(range(8))


def test_average_needs_18_hours(data):
    assert js("N.monitors(data).map((m) => m.pm25)", data) == [100, 200, None, 300, None]


def test_near_a_monitor(data):
    r = js("N.near(data, 28.02, 77.0)", data)
    assert (r["kind"], r["monitor"]["label"], r["pm25"], r["silent"]) == ("monitor", "A, Agra", 100, None)
    assert [m["label"] for m in r["others"]] == ["B, Agra"]                 # D is over 100 km away


def test_a_closer_monitor_without_readings_is_named(data):
    r = js("N.near(data, 28.2, 77.0)", data)
    assert (r["monitor"]["label"], r["silent"]["label"]) == ("B, Agra", "C, Agra")


def test_far_from_every_monitor_uses_the_model(data):
    r = js("N.near(data, 28.5, 77.5)", data)
    assert r["kind"] == "model" and r["pm25"] == pytest.approx(25)          # middle of the four corners
    assert r["others"][0]["label"] == "B, Agra" or r["others"][0]["label"] == "D, New Delhi"


def test_outside_india(data):
    assert js("N.near(data, 51.5, -0.1)", data) == {"kind": "outside"}


def test_city_is_its_middle_monitor(data):
    r = js("N.city(data, 'Agra')", data)
    assert (r["kind"], r["pm25"], r["total"], [m["pm25"] for m in r["others"]]) == ("city", 150, 3, [200, 100])


def test_city_with_silent_monitors_uses_the_model(data):
    r = js("N.city(data, 'Quiet')", data)
    assert r["kind"] == "model" and r["pm25"] == pytest.approx(25)


def test_search():
    found = js("N.search([{name: 'Agra', also: ''}, {name: 'Bengaluru', also: 'Bangalore'}, {name: 'Nagaur', also: ''}], 'ag')"
               ".map((c) => c.name)")
    assert found == ["Agra", "Nagaur"]
    assert js("N.search([{name: 'Bengaluru', also: 'Bangalore'}], 'banga').length") == 1


def test_weather_is_the_same_24_hours(data):
    w = js("N.weatherAt(data, 28.5, 77.5)", data)
    assert (w["lid"], w["from"], w["low"], w["light"]) == (400, "north-west", True, True)
    assert w["speed"] == pytest.approx(4.243, abs=0.001)


@pytest.mark.parametrize("u, v, origin", [(0, -20, "north"), (-20, 0, "east"), (0, 20, "south"), (20, 0, "west")])
def test_wind_is_named_by_where_it_comes_from(data, u, v, origin):
    data["wx"]["u"], data["wx"]["v"] = [[u] * 4] * 10, [[v] * 4] * 10
    w = js("N.weatherAt(data, 28.5, 77.5)", data)
    assert (w["from"], w["light"]) == (origin, False)


def test_wind_that_keeps_turning_has_no_direction(data):
    data["wx"]["u"], data["wx"]["v"] = [[20] * 4, [-20] * 4] * 5, [[0] * 4] * 10
    w = js("N.weatherAt(data, 28.5, 77.5)", data)
    assert (w["from"], w["speed"]) == (None, 20)


def test_places_carry_their_weather(data):
    assert js("[N.near(data, 28.02, 77.0), N.near(data, 28.5, 77.5), N.city(data, 'Agra'), N.city(data, 'Quiet')]"
              ".map((r) => Boolean(r.weather))", data) == [True] * 4
    assert js("N.weatherAt(data, 51.5, -0.1)", data) is None


def test_low_lid_matches_the_alert_rule():
    from api.tomorrow import MIXING_BELOW_M
    assert f"LOW_LID_M = {MIXING_BELOW_M};" in SCRIPT.read_text()


# ---------- the India alert ----------

def alert_data(today=100, lid=600, rain=0.1, state="West Bengal", with_rain=True):
    """24 past hours and all of tomorrow (IST), in 3-hour steps, on a 2x2 weather grid."""
    times = [f"2026-12-17T{h:02d}:00:00+05:30" for h in range(3, 24, 3)] + ["2026-12-18T00:00:00+05:30"] + [
        f"2026-12-18T{h:02d}:00:00+05:30" for h in range(3, 24, 3)] + ["2026-12-19T00:00:00+05:30"]
    past, ahead = 8, 8
    wx = {"size": 1.0, "nx": 2, "ny": 2, "cells": [0, 1, 2, 3],
          "u": [[1] * 4] * 16, "v": [[1] * 4] * 16, "lid": [[300] * 4] * past + [[lid] * 4] * ahead}
    if with_rain:
        wx["rain"] = [[5] * 4] * past + [[rain / 8] * 4] * ahead
    return {"generated": "2026-12-17T18:00:00+00:00",          # 23:30 IST, 17 Dec
            "times": times, "origin": [88.0, 22.0], "pm": {"size": 1.0, "nx": 2, "ny": 2, "cells": [0, 1, 2, 3],
            "pm25": [[50] * 4] * 16}, "wx": wx,
            "stations": [{"id": 1, "name": "Ballygunge, Kolkata - WBPCB", "lat": 22.5, "lon": 88.4, "state": state,
                          "v": [today] * past + [None] * ahead}]}


def test_tomorrow_is_the_next_ist_day_after_the_file():
    got = js("N.tomorrowSteps(data)", alert_data())
    assert got == {"ks": list(range(8, 16)), "date": "2026-12-18"}


def test_alert_fires_when_all_three_signs_are_there():
    a = js("N.alertFor(data, N.near(data, 22.51, 88.41))", alert_data())
    assert a["kind"] == "rest" and a["alert"] is True
    assert a["town"] == "Kolkata" and a["tested"] == [5, 5]
    assert round(a["lid"]) == 600 and round(a["rain"], 1) == 0.1


@pytest.mark.parametrize("change", [{"today": 75}, {"lid": 1000}, {"rain": 1.0}])
def test_any_missing_sign_means_no_alert(change):
    a = js("N.alertFor(data, N.near(data, 22.51, 88.41))", alert_data(**change))
    assert a["kind"] == "rest" and a["alert"] is False


def test_the_plain_and_delhi_get_no_rest_of_india_alert():
    assert js("N.alertFor(data, N.near(data, 22.51, 88.41)).kind", alert_data(state="Uttar Pradesh")) == "plain"
    assert js("N.alertFor(data, N.near(data, 22.51, 88.41)).kind", alert_data(state="Delhi")) == "delhi"


def test_no_alert_for_an_estimate_or_without_tomorrows_rain():
    assert js("N.alertFor(data, N.near(data, 22.9, 88.9)).kind", alert_data()) == "estimate"
    assert js("N.alertFor(data, N.near(data, 22.51, 88.41)).kind", alert_data(with_rain=False)) == "waiting"


def test_the_page_uses_the_tested_rule():
    import india_alert
    rule = js("N.ALERT", alert_data())
    assert (rule["T"], rule["H"], rule["RAIN"]) == (75, 1000, 1)
    assert india_alert.chosen_from_plan(india_alert.PLAN.read_text())["Rest"] == (75, 1000)
    import pandas as pd
    r = pd.read_csv(india_alert.RESULTS / "india_alert_test.csv")
    tuned = r[(r.rule == "tuned") & (r.region == "Rest") & (r.level != "region")]
    assert js("N.TESTED", alert_data()) == {c: [int(w), int(n)] for c, w, n in
                                             zip(tuned.level, tuned.onsets_warned, tuned.onsets)}


def test_forecast_day_is_today_after_midnight(data):
    # 1 Jan in India: 31 Dec 18:00 UTC is 23:30 IST, 31 Dec 19:00 UTC is 00:30 IST
    at = lambda iso: f"N.dayWord('2027-01-01', new Date('{iso}'))"
    assert js(at("2026-12-31T18:00:00Z"), data) == "tomorrow"
    assert js(at("2026-12-31T19:00:00Z"), data) == "today"
    assert js(at("2027-01-01T19:00:00Z"), data) is None


def test_readings_end_is_where_most_monitors_stop(data):
    assert js("N.readingsEnd(data)", data) == 7
    for st in data["stations"]:
        st["v"] = st["v"][:3] + [None] * 7
    assert js("N.readingsEnd(data)", data) == 2
