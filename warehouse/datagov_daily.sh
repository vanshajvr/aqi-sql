#!/bin/zsh
# warehouse/datagov_daily.sh
#
# The once-a-day data.gov.in snapshot, run by launchd on a home Mac at 23:30
# (data.gov.in refuses cloud servers; see load_raw.py). install_datagov_daily.sh
# copies this to ~/Library/Application Support/aqi-sql/ and schedules it there,
# because macOS doesn't let background jobs read ~/Desktop.
#
# Each run fetches the latest load_raw.py from the repository's main branch,
# so a pushed fix needs no reinstall. The key comes from the login Keychain;
# Google Cloud access is a short-lived token from the separate `aqi-sql`
# gcloud configuration (the default one, and application-default
# credentials, are left alone). If the Mac is asleep at 23:30, launchd runs it
# on wake; the snapshot records which 24 hours it covers either way.
set -euo pipefail

DIR="$HOME/Library/Application Support/aqi-sql"
LOG="$HOME/Library/Logs/aqi-sql-datagov.log"
RAW="https://raw.githubusercontent.com/vanshajvr/aqi-sql/main/warehouse"
GCLOUD="${GCLOUD:-$HOME/google-cloud-sdk/bin/gcloud}"

exec >>"$LOG" 2>&1
echo "=== $(date '+%Y-%m-%d %H:%M:%S %Z')"

# Just after wake the network can take a minute to come back.
for attempt in 1 2 3 4 5; do
  curl -fsS -m 60 "$RAW/load_raw.py" -o "$DIR/load_raw.py.new" && break
  [[ $attempt == 5 ]] && { echo "FAILED: couldn't download load_raw.py"; exit 1; }
  sleep 60
done
mv "$DIR/load_raw.py.new" "$DIR/load_raw.py"

export CLOUDSDK_ACTIVE_CONFIG_NAME=aqi-sql
export GCP_PROJECT=aqi-sql-warehouse
export GCP_ACCESS_TOKEN="$("$GCLOUD" auth print-access-token)"
export DATAGOV_API_KEY="$(security find-generic-password -a aqi-sql -s datagov-api-key -w)"

if "$DIR/venv/bin/python" "$DIR/load_raw.py" datagov; then
  echo "OK"
else
  echo "FAILED"
  exit 1
fi
