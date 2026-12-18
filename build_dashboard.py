"""
build_dashboard.py

Builds the site: six static pages in site/, each a page body from
templates/pages/ wrapped in the shared layout templates/base.html. Run during
the Docker build, after fetch_data.py; api/main.py serves the pages.

  /          home: the question and three answers
  /now       latest readings (live, fetched in the browser)
  /map       the India map
  /findings  the story, one chapter at a time
  /explore   the station tools
  /method    sources, the SQL, how sure, download

Charts are built here, in Python, from the SQL results, and inlined into the
page that shows them.
"""
import re
from pathlib import Path
from string import Template

from api.assets import asset_version
from dashboard.data import load_all
from dashboard.table import build as build_station_table
from dashboard.theme import to_div
from dashboard.charts import (
    worst_stations,
    trend,
    event_clustering,
    rolling_average,
    severity_breakdown,
    comparison,
    hotspots,
    alerts,
    fires,
    then_now,
    diwali,
    coverage,
    lockdown,
    fingerprint,
    weather,
)

ROOT = Path(__file__).parent
DB_PATH = ROOT / "data" / "aqi.db"
QUERIES_DIR = ROOT / "queries"
TEMPLATES = ROOT / "templates"
OUT_DIR = ROOT / "site"

PLOTLY = ('<!-- Must match the Python plotly version pinned in requirements.txt: plotly==7.0.0 '
          'bundles plotly.js 4.0.0. -->\n<script src="https://cdn.plot.ly/plotly-4.0.0.min.js"></script>')
MAPLIBRE = ('<link rel="stylesheet" href="https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.css">\n'
            '<script defer src="https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.js"></script>')

# (slug, template, nav label, icon, <title>, description, footer note, extra <head>, scripts)
PAGES = [
    ("home", "home.html", "Home", "i-home", "aqi-sql · Is India's bad air the place, or the people?",
     "India's air quality analysed in SQL: what the weather explains, what the region adds, and what each city adds itself.",
     "Built in SQL on 120,000 station-days, 2015&ndash;2026", "", []),
    ("now", "now.html", "Latest", "i-near", "Latest readings · aqi-sql",
     "The last 24 hours of air near you, in any Indian city with a government monitor, and whether tomorrow looks bad in Delhi.",
     "Monitors: CPCB via OpenAQ &middot; forecast: Open-Meteo &middot; news: Google News", MAPLIBRE,
     ["map.js", "gl_base.js", "live.js", "near_you.js"]),
    ("map", "map.html", "Map", "i-map", "India map · aqi-sql",
     "India's PM2.5 hour by hour: a model's estimate, official monitors and the wind.",
     "Model: CAMS via Open-Meteo &middot; monitors: CPCB via OpenAQ &middot; boundaries: DataMeet", MAPLIBRE,
     ["gl_base.js", "india_map.js"]),
    ("findings", "findings.html", "Findings", "i-book", "Findings · aqi-sql",
     "What drives Delhi's air, and the open question of the northern plain, one chapter at a time.",
     "Every number comes from a SQL file in queries/", PLOTLY, []),
    ("explore", "explore.html", "Explore", "i-grid", "Explore the stations · aqi-sql",
     "Station map, rankings, comparisons and rolling averages for Delhi's 37 monitors, 2015-2026.",
     "Data: CPCB via Kaggle, OpenAQ and CPCB's portal", PLOTLY + "\n" + MAPLIBRE,
     ["dashboard.js", "subtabs.js", "compare.js", "map.js", "gl_base.js", "station_map.js"]),
    ("method", "method.html", "Method", "i-doc", "Method & data · aqi-sql",
     "Sources, the SQL, how sure the results are, what the data got wrong, and the download.",
     "Pipeline: GitHub Actions, BigQuery and dbt alongside the SQL", "", []),
]
NAV = ["now", "map", "findings", "explore", "method"]          # top bar (the logo is home)
TABBAR = ["home", "now", "map", "findings", "explore"]        # phone bottom bar


def href(slug):
    return "/" if slug == "home" else f"/{slug}"


def nav_links(active, slugs, cls):
    info = {p[0]: p for p in PAGES}
    out = []
    for slug in slugs:
        _, _, label, icon, *_ = info[slug]
        current = ' aria-current="page"' if slug == active else ""
        out.append(f'<a class="{cls}" href="{href(slug)}"{current}>'
                   f'<svg class="ic"><use href="#{icon}"/></svg><span>{label}</span></a>')
    return "".join(out)


def charts():
    data = load_all(DB_PATH, QUERIES_DIR)
    station_names = data["station_names"]
    df06 = data["df06"]
    compare_json, compare_ids = comparison.build_comparison_payload(data["df23"], data["df21"], df06, station_names)
    severe, ratio = then_now.build_winters(data["df25"])
    return {
        "worst_stations": to_div(worst_stations.build(data["df21"])),
        "yoy": to_div(trend.build(data["df22"])),
        "event": to_div(event_clustering.build(data["df04"])),
        "rolling": to_div(rolling_average.build(data["df23"], data["df21"], station_names)),
        "severity": to_div(severity_breakdown.build(data["df05"], df06, station_names)),
        "hotspots": to_div(hotspots.build(data["df16"])),
        "alert_tradeoff": to_div(alerts.build_tradeoff(data["df17"])),
        "alert_table": alerts.build_table(data["df17"]),
        "fires": to_div(fires.build(data["df18"])),
        "then_now_severe": to_div(severe),
        "then_now_ratio": to_div(ratio),
        "then_now_stubble": to_div(then_now.build_stubble(data["df20"])),
        "then_now_daynight": to_div(then_now.build_daynight(data["df27"])),
        "diwali": to_div(diwali.build(data["df07"])),
        "coverage": to_div(coverage.build(data["df08"], station_names)),
        "lockdown": to_div(lockdown.build(data["df09"], data["df15"])),
        "weather_monthly": to_div(weather.build_monthly(data["df12"])),
        "weather_excess": to_div(weather.build_excess(data["df13"])),
        "fingerprint": to_div(fingerprint.build(data["df10"])),
        "table": build_station_table(df06, data["df21"], station_names),
        "station_options_a": comparison.build_station_options(compare_ids, station_names, compare_ids[0]),
        "station_options_b": comparison.build_station_options(compare_ids, station_names, compare_ids[1]),
        "compare_data_json": compare_json,
    }


def render(values, out_dir=OUT_DIR, templates=TEMPLATES):
    """Writes every page; returns {slug: path}. Templates use $placeholders
    (string.Template), and .substitute() raises on a missing one, so a typo
    can't ship silently."""
    base = Template((templates / "base.html").read_text())
    out_dir.mkdir(parents=True, exist_ok=True)
    written = {}
    version = asset_version(ROOT / "static")
    for slug, tpl, _, _, title, desc, foot, head, scripts in PAGES:
        body = Template((templates / "pages" / tpl).read_text()).substitute(values)
        script_tags = "".join(f'<script defer src="/static/{s}"></script>\n' for s in scripts)
        if slug == "explore":
            script_tags = f"<script>window.COMPARE_DATA = {values['compare_data_json']};</script>\n" + script_tags
        html = base.substitute(
            title=title, description=desc, page=slug, head_extra=head, body=body, footer_note=foot,
            nav=nav_links(slug, NAV, "l"), tabbar=nav_links(slug, TABBAR, "t"), scripts=script_tags)
        html = re.sub(r'(="/static/[\w-]+\.(?:js|css))"', rf'\1?v={version}"', html)
        path = out_dir / ("index.html" if slug == "home" else f"{slug}.html")
        path.write_text(html)
        written[slug] = path
    return written


def main():
    for slug, path in render(charts()).items():
        print(f"{slug:9} {path.relative_to(ROOT)} ({path.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
