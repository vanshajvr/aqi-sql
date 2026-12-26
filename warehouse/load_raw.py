"""
warehouse/load_raw.py

The "EL" of the warehouse: lands source data in BigQuery's raw dataset
exactly as it came, every column as text, plus two columns of our own:
_source_file (which file or API call it came from) and _loaded_at (when).
Typing, cleaning and deduplication are dbt's job (warehouse/dbt), so a bad
rule can always be fixed and re-run against untouched raw data.

Three commands:

  backfill   One-time load of the history from data/raw (not in git; see
             README). Each table is replaced, so re-running is safe.
               kaggle_stations, kaggle_station_day, station_coords
                                      Kaggle, 2015 - Jul 2020
               cpcb_daily_2020_2021, cpcb_daily_2022_2026
                                      CPCB's own daily downloads
               openaq_daily           OpenAQ daily values, long format

  hourly     Appends the last HOURLY_DAYS days of the live recorder's
             hourly readings (record_live.py's data/live/hourly/*.csv,
             OpenAQ's copy of CPCB's station data, ug/m3). OpenAQ fills
             hours in late, so the same station-hour arrives in several
             loads; dbt keeps the newest.

  datagov    Appends one snapshot of data.gov.in's "Real time Air Quality
             Index" feed: all of India (~500 stations), or one state with
             --state. Run once a day: each snapshot already covers the last
             24 hours, and the feed keeps no history, so a day not saved is
             gone. data.gov.in refuses cloud servers (GitHub: no connection;
             Google Cloud, even in Mumbai: 403 with a key), so it runs from a
             home machine (warehouse/datagov_daily.sh). Its min/max/avg are CPCB's AQI
             sub-indices over the last 24 hours, not concentrations (checked
             against OpenAQ: Punjabi Bagh PM2.5 min 44 ug/m3 is sub-index 73,
             and the feed said 73). So it's the official AQI to check our own
             against, not a source of readings.

Settings come from the environment (or .env):
  GCP_PROJECT        required
  BQ_RAW_DATASET     default aqi_raw
  BQ_LOCATION        default asia-south1 (Mumbai)
  GCP_ACCESS_TOKEN   optional: a token from `gcloud auth print-access-token`,
                     so a local run needn't touch application-default
                     credentials. In GitHub Actions, keyless auth sets those.
  DATAGOV_API_KEY    for `datagov`

    python3 warehouse/load_raw.py backfill [--raw data/raw]
    python3 warehouse/load_raw.py hourly --live store/data/live
    python3 warehouse/load_raw.py datagov [--state Delhi]
"""
import argparse
import csv
import io
import os
import shutil
import subprocess
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent

BACKFILL = {                      # raw table -> file in data/raw
    "kaggle_stations": "stations.csv",
    "kaggle_station_day": "station_day.csv",
    "station_coords": "station_coords.csv",
    "cpcb_daily_2020_2021": "cpcb_combined_2020_2021.csv",
    "cpcb_daily_2022_2026": "cpcb_combined_2022_2026.csv",
    "openaq_daily": "openaq_raw.csv",
}
HOURLY_TABLE = "openaq_hourly"
HOURLY_DAYS = 7                   # record_live.py re-fetches 7 days, so loading 7 catches every revision
DATAGOV_TABLE = "datagov_aqi_snapshots"
DATAGOV_URL = "https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"
DATAGOV_FIELDS = ["country", "state", "city", "station", "last_update", "latitude",
                  "longitude", "pollutant_id", "min_value", "max_value", "avg_value"]
DATAGOV_PAGE = 500
# data.gov.in stalls requests that identify as python-requests (60 s timeouts;
# the same request with any other User-Agent answers in ~1.5 s), so name ours.
USER_AGENT = "aqi-sql-warehouse-loader/1.0"
DATAGOV_MIN_ROWS = 50             # one state: Delhi alone has ~400
DATAGOV_FULL_ROWS = 3000          # all India: a full feed has ~4,000
DATAGOV_REFILLS = 4               # an incomplete feed is asked again this many times,
DATAGOV_REFILL_WAIT = 600         # this many seconds apart (the Google token lasts an hour)
ATTEMPTS = 3
RETRY_WAIT = 20

SYMBOLS = {"µ": "u", "³": "3", "°": "deg", "%": "pct", "²": "2"}


def clean_header(names):
    """Column names BigQuery accepts: 'PM2.5 (µg/m³)' -> 'pm2_5_ug_m3'.

    Only the name changes, never a value. A name that comes out empty or
    repeated gets a numeric suffix, so no column is lost."""
    out, seen = [], set()
    for i, name in enumerate(names):
        for sym, word in SYMBOLS.items():
            name = name.replace(sym, word)
        name = re.sub(r"[^0-9a-zA-Z]+", "_", name).strip("_").lower() or f"col_{i}"
        if name[0].isdigit():
            name = "c_" + name
        base, n = name, 2
        while name in seen:
            name, n = f"{base}_{n}", n + 1
        seen.add(name)
        out.append(name)
    return out


def read_csv_text(text, source, loaded_at):
    """CSV text -> (columns, rows), all text, with _source_file and _loaded_at added."""
    reader = csv.reader(io.StringIO(text.lstrip("﻿")))
    header = next(reader)
    columns = clean_header(header) + ["_source_file", "_loaded_at"]
    stamp = loaded_at.isoformat()
    rows = [row + [""] * (len(header) - len(row)) + [source, stamp]
            for row in reader if any(cell.strip() for cell in row)]
    bad = [r for r in rows if len(r) != len(columns)]
    if bad:
        raise ValueError(f"{source}: {len(bad)} rows have more cells than the header")
    return columns, rows


def recent_hourly(columns, rows, now, days=HOURLY_DAYS):
    """Rows whose hour_start is within the last `days` days of `now`."""
    i = columns.index("hour_start")
    since = now - timedelta(days=days)
    return [r for r in rows if datetime.fromisoformat(r[i]) >= since]


def datagov_rows(records, source, loaded_at):
    """data.gov.in records -> (columns, rows). Fails if the feed's fields change."""
    columns = DATAGOV_FIELDS + ["_source_file", "_loaded_at"]
    rows = []
    for rec in records:
        missing = [f for f in DATAGOV_FIELDS if f not in rec]
        if missing:
            raise ValueError(f"data.gov.in record is missing {missing}: the feed's layout changed")
        rows.append([str(rec[f]) for f in DATAGOV_FIELDS] + [source, loaded_at.isoformat()])
    return columns, rows


def redact(text, key):
    """Text with the API key removed, wherever and however it appears."""
    text = re.sub(r"(api-key=)[^&\s'\")]+", r"\1***", text)
    return text.replace(key, "***") if key else text


def with_retries(fetch, sleep=time.sleep):
    for attempt in range(1, ATTEMPTS + 1):
        try:
            return fetch()
        except (requests.RequestException, ValueError) as exc:
            if attempt == ATTEMPTS:
                raise
            print(f"  attempt {attempt} failed ({exc}); retrying", flush=True)
            sleep(RETRY_WAIT * attempt)


def fetch_datagov(key, state=None, get=requests.get, sleep=time.sleep):
    """Every record in the feed (one state's, if given), page by page."""
    records, offset = [], 0
    while True:
        def page():
            try:
                r = get(DATAGOV_URL, timeout=60, headers={"User-Agent": USER_AGENT}, params={
                    "api-key": key, "format": "json", "limit": DATAGOV_PAGE,
                    "offset": offset, **({"filters[state]": state} if state else {})})
                r.raise_for_status()
            except requests.RequestException as exc:
                # requests puts the full URL, key included, in its messages;
                # those reach logs, so re-raise without it (and without the chain).
                raise requests.RequestException(
                    f"{type(exc).__name__}: {redact(str(exc), key)}") from None
            body = r.json()
            if body.get("status") != "ok":
                raise ValueError(f"data.gov.in says {body.get('status')}: {body.get('message')}")
            return body
        body = with_retries(page, sleep)
        batch = body.get("records", [])
        records += batch
        offset += len(batch)
        if not batch or offset >= int(body.get("total", 0)):
            return records


def fetch_full_datagov(key, state=None, fetch=fetch_datagov, sleep=time.sleep):
    """(records, complete). The feed is sometimes only part-filled: on 17 December
    2026 it held 156 rows, two states. So wait for it, and keep the fullest answer."""
    need = DATAGOV_MIN_ROWS if state else DATAGOV_FULL_ROWS
    best = []
    for attempt in range(DATAGOV_REFILLS + 1):
        if attempt:
            print(f"  only {len(best)} rows, expected {need}+; asking again in "
                  f"{DATAGOV_REFILL_WAIT // 60} minutes", flush=True)
            sleep(DATAGOV_REFILL_WAIT)
        try:
            records = fetch(key, state)
        except (requests.RequestException, ValueError) as exc:
            if attempt == DATAGOV_REFILLS and not best:
                raise
            print(f"  feed not answering ({exc})", flush=True)
            continue
        best = max(best, records, key=len)
        if len(best) >= need:
            return best, True
    return best, False


# --- BigQuery -----------------------------------------------------------------

def load_env(path=ROOT / ".env"):
    if path.exists():
        for line in path.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def settings():
    project = os.environ.get("GCP_PROJECT")
    if not project:
        sys.exit("Set GCP_PROJECT (environment or .env)")
    return (project, os.environ.get("BQ_RAW_DATASET", "aqi_raw"),
            os.environ.get("BQ_LOCATION", "asia-south1"))


TOKEN_LIFE = 600                  # seconds before a token is fetched again from gcloud


def gcloud_path():
    found = shutil.which("gcloud")
    home = Path.home() / "google-cloud-sdk" / "bin" / "gcloud"
    return found or (str(home) if home.exists() else None)


def token_credentials(token, gcloud=None, run=subprocess.run):
    """Credentials for a token from `gcloud auth print-access-token`. A plain token
    can't renew itself, and the nightly snapshot can wait 40 minutes for the feed
    (on 20 December 2026 the token expired before the load). So when gcloud is
    here, ask it again for a token, from the same configuration, once this one is
    TOKEN_LIFE old. The configuration comes from CLOUDSDK_ACTIVE_CONFIG_NAME, so
    the default one is never touched."""
    from google.auth import credentials

    class GcloudToken(credentials.Credentials):
        def __init__(self):
            super().__init__()
            self.token = token
            self.expiry = self._later()

        @staticmethod
        def _later():
            return datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(seconds=TOKEN_LIFE)

        def refresh(self, request):
            if not gcloud:
                raise RuntimeError("the access token expired and gcloud isn't available to renew it")
            out = run([gcloud, "auth", "print-access-token"], capture_output=True, text=True, check=True)
            self.token = out.stdout.strip()
            self.expiry = self._later()

    return GcloudToken()


def client_for(project, location):
    from google.cloud import bigquery
    token = os.environ.get("GCP_ACCESS_TOKEN")
    if token:
        return bigquery.Client(project=project, location=location,
                               credentials=token_credentials(token, gcloud_path()))
    return bigquery.Client(project=project, location=location)


def ensure_dataset(client, dataset, location):
    from google.cloud import bigquery
    ds = bigquery.Dataset(f"{client.project}.{dataset}")
    ds.location = location
    ds.description = "Source data exactly as received (all text). See warehouse/load_raw.py."
    client.create_dataset(ds, exists_ok=True)


def load(client, dataset, table, columns, rows, append):
    """One load job. Append tables are partitioned by load day."""
    from google.cloud import bigquery
    schema = [bigquery.SchemaField(c, "TIMESTAMP" if c == "_loaded_at" else "STRING")
              for c in columns]
    config = bigquery.LoadJobConfig(
        schema=schema, source_format=bigquery.SourceFormat.CSV, skip_leading_rows=1,
        allow_quoted_newlines=True,
        write_disposition="WRITE_APPEND" if append else "WRITE_TRUNCATE")
    if append:
        config.time_partitioning = bigquery.TimePartitioning(field="_loaded_at")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(columns)
    writer.writerows(rows)
    job = client.load_table_from_file(io.BytesIO(buf.getvalue().encode()),
                                      f"{client.project}.{dataset}.{table}", job_config=config)
    job.result()
    print(f"  {dataset}.{table}: {'+' if append else ''}{len(rows):,} rows", flush=True)


def backfill(client, dataset, raw_dir, now):
    for table, name in BACKFILL.items():
        path = raw_dir / name
        columns, rows = read_csv_text(path.read_text(encoding="utf-8"), name, now)
        load(client, dataset, table, columns, rows, append=False)


def hourly(client, dataset, live_dir, now):
    columns, rows = None, []
    for path in sorted((live_dir / "hourly").glob("*.csv")):
        cols, file_rows = read_csv_text(path.read_text(encoding="utf-8"), f"hourly/{path.name}", now)
        if columns and cols != columns:
            raise ValueError(f"{path.name} has different columns from the other months")
        columns = cols
        rows += recent_hourly(cols, file_rows, now)
    if not rows:
        raise SystemExit(f"No hourly readings from the last {HOURLY_DAYS} days in {live_dir}/hourly")
    load(client, dataset, HOURLY_TABLE, columns, rows, append=True)


def datagov(client, dataset, now, state=None):
    key = os.environ.get("DATAGOV_API_KEY")
    if not key:
        sys.exit("Set DATAGOV_API_KEY (environment or .env)")
    records, complete = fetch_full_datagov(key, state)
    if not records:
        raise SystemExit("data.gov.in returned no records")
    columns, rows = datagov_rows(records, "api.data.gov.in", now)
    load(client, dataset, DATAGOV_TABLE, columns, rows, append=True)
    if not complete:              # saved, because the feed keeps no history, but not a success
        raise SystemExit(f"INCOMPLETE: data.gov.in gave only {len(records)} rows; saved what there was")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=["backfill", "hourly", "datagov"])
    parser.add_argument("--raw", type=Path, default=ROOT / "data" / "raw")
    parser.add_argument("--live", type=Path, default=ROOT / "data" / "live")
    parser.add_argument("--state", help="datagov: one state only, as the feed spells it")
    args = parser.parse_args()
    load_env()
    project, dataset, location = settings()
    client = client_for(project, location)
    ensure_dataset(client, dataset, location)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    if args.command == "backfill":
        backfill(client, dataset, args.raw, now)
    elif args.command == "hourly":
        hourly(client, dataset, args.live, now)
    else:
        datagov(client, dataset, now, args.state)


if __name__ == "__main__":
    main()
