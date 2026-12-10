#!/bin/bash
# Start the Reason Analyzer in a GitHub Codespace.
#
# The dev container runs this when the codespace starts and again whenever
# you reconnect. If the page is already up, it leaves that copy running, so
# a reconnect does not start a second one.
#
# To start the page again yourself: Terminal menu, Run Task, Restart Reason Analyzer.
# That runs: bash .devcontainer/start.sh restart

set -eu

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PORT=8765
LOG=/tmp/reason-analyzer.log
PID=/tmp/reason-analyzer.pid
LOCK=/tmp/reason-analyzer.lock
MODE="${1:-}"

if command -v python3 >/dev/null 2>&1; then
  PY=python3
elif command -v python >/dev/null 2>&1; then
  PY=python
else
  echo "Python is not available in this codespace."
  exit 1
fi

listening() {
  "$PY" -c "import socket; socket.create_connection(('127.0.0.1', ${PORT}), 1).close()" >/dev/null 2>&1
}

wait_for_packages() {
  local i=0
  until "$PY" -c "import reportlab" >/dev/null 2>&1; do
    i=$((i + 1))
    if [[ "$i" -gt 60 ]]; then
      echo "The program is still installing. Wait a minute, then use Terminal, Run Task, Restart Reason Analyzer."
      exit 1
    fi
    sleep 2
  done
}

stop_server() {
  if [[ -f "$PID" ]]; then
    kill "$(cat "$PID")" >/dev/null 2>&1 || true
    rm -f "$PID"
  fi
  local pid args
  while read -r pid args; do
    case "$args" in
      *app.py*--no-browser*) kill "$pid" >/dev/null 2>&1 || true ;;
    esac
  done < <(ps -eo pid=,args=)
  local i=0
  while listening; do
    i=$((i + 1))
    if [[ "$i" -gt 25 ]]; then
      echo "The page is still running and could not be stopped."
      exit 1
    fi
    sleep 0.2
  done
}

wait_until_up() {
  local i=0
  until listening; do
    i=$((i + 1))
    if [[ "$i" -gt 40 ]]; then
      echo "The page did not start."
      if [[ -f "$LOG" ]]; then
        tail -n 20 "$LOG" || true
      fi
      exit 1
    fi
    sleep 0.25
  done
  echo "Reason Analyzer is running at http://127.0.0.1:${PORT}/"
}

wait_for_packages

exec 9>"$LOCK"
if [[ "$MODE" == "restart" ]]; then
  flock 9
  stop_server
  flock -u 9
  # Run in this terminal so you can see it and stop it.
  exec "$PY" app.py --no-browser
fi

if ! flock -n 9; then
  flock -w 30 9 || {
    if listening; then
      echo "Reason Analyzer is already running at http://127.0.0.1:${PORT}/"
      exit 0
    fi
    echo "The page is still starting. Wait a moment, then refresh."
    exit 0
  }
fi

if listening; then
  echo "Reason Analyzer is already running at http://127.0.0.1:${PORT}/"
  exit 0
fi

: >"$LOG"
# --no-browser: the codespace opens the browser tab for port 8765 itself.
# Close the lock (fd 9) in the server so a later start is not stuck waiting.
nohup "$PY" app.py --no-browser </dev/null >>"$LOG" 2>&1 9>&- &
echo $! >"$PID"
disown || true
wait_until_up
exit 0
