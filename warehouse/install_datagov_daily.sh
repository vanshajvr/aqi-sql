#!/bin/zsh
# warehouse/install_datagov_daily.sh
#
# Sets up the 23:30 data.gov.in snapshot on this Mac (see datagov_daily.sh):
#   1. ~/Library/Application Support/aqi-sql/ with its own Python packages
#   2. the key from .env into the login Keychain (re-run after changing the key)
#   3. a launchd job, com.aqi-sql.datagov-daily, at 23:30 every day
# Run from the repository root:  zsh warehouse/install_datagov_daily.sh
# Remove:  launchctl bootout gui/$(id -u)/com.aqi-sql.datagov-daily
#          rm ~/Library/LaunchAgents/com.aqi-sql.datagov-daily.plist
set -euo pipefail

DIR="$HOME/Library/Application Support/aqi-sql"
PLIST="$HOME/Library/LaunchAgents/com.aqi-sql.datagov-daily.plist"
LABEL=com.aqi-sql.datagov-daily
PYTHON="${PYTHON:-python3}"

mkdir -p "$DIR" "$HOME/Library/Logs" "$HOME/Library/LaunchAgents"
cp warehouse/datagov_daily.sh "$DIR/datagov_daily.sh"
chmod 700 "$DIR/datagov_daily.sh"

# A real interpreter, not a venv's, so the new venv doesn't depend on the repo's.
BASE=$("$PYTHON" -c 'import sys; print(getattr(sys, "_base_executable", sys.executable))')
[[ -d "$DIR/venv" ]] || "$BASE" -m venv "$DIR/venv"
"$DIR/venv/bin/pip" install -q --disable-pip-version-check -r warehouse/requirements.txt

KEY=$(grep '^DATAGOV_API_KEY=' .env | cut -d= -f2- | tr -d "\"' \r\n")
[[ -n "$KEY" ]] || { echo "No DATAGOV_API_KEY in .env"; exit 1; }
security add-generic-password -U -a aqi-sql -s datagov-api-key -w "$KEY"
echo "Key stored in the login Keychain (aqi-sql / datagov-api-key)"

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array><string>/bin/zsh</string><string>$DIR/datagov_daily.sh</string></array>
  <key>StartCalendarInterval</key>
  <dict><key>Hour</key><integer>23</integer><key>Minute</key><integer>30</integer></dict>
</dict>
</plist>
EOF
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "Scheduled: $LABEL at 23:30 daily. Log: ~/Library/Logs/aqi-sql-datagov.log"
