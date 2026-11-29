#!/usr/bin/env bash
# Stop the Service Manager portal (and only this one — matched by app.main:app).
set -uo pipefail
PORT="${PORTAL_PORT:-8025}"
# Under launchd (Mac login agent, KeepAlive) a kill would just be undone: unload
# the job instead. It comes back at the next login, or with
#   launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.lilak.portal.plist
if [ "$(uname)" = Darwin ] && launchctl print "gui/$(id -u)/com.lilak.portal" >/dev/null 2>&1; then
  echo "Stopping launchd job com.lilak.portal"
  launchctl bootout "gui/$(id -u)/com.lilak.portal"
  exit $?
fi
pids=$(lsof -ti ":$PORT" -sTCP:LISTEN 2>/dev/null || true)
if [ -z "$pids" ]; then
  echo "Nothing listening on :$PORT"
  exit 0
fi
echo "Stopping portal on :$PORT (pids: $pids)"
kill $pids 2>/dev/null || true
sleep 1
for p in $pids; do kill -9 "$p" 2>/dev/null || true; done
