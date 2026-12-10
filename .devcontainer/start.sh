#!/bin/bash
# Start the Reason Analyzer in a GitHub Codespace.
#
# The dev container runs this when you connect, including the first time.
# It does not run before you connect, so the page can open in the preview.
# If the page is already up, this leaves that copy running.
#
# To start the page again yourself: Terminal menu, Run Task, Restart Reason Analyzer.
# That runs: bash .devcontainer/start.sh restart

set -eu

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PORT=8765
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

PORTS_HINT="If the page doesn't open by itself, click the Ports tab at the bottom, then the globe icon next to port 8765."

say_ports() {
  if [[ -n "${CODESPACES:-}" ]]; then
    echo "$PORTS_HINT"
  fi
}

wait_for_packages() {
  local i=0
  until "$PY" -c "import reportlab" >/dev/null 2>&1 && command -v pdftohtml >/dev/null 2>&1 && command -v pdfinfo >/dev/null 2>&1; do
    i=$((i + 1))
    if [[ "$i" -gt 60 ]]; then
      echo "The program is still installing. Wait a minute, then use Terminal, Run Task, Restart Reason Analyzer."
      say_ports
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

wait_for_packages

exec 9>"$LOCK"
if [[ "$MODE" == "restart" ]]; then
  flock 9
  stop_server
  say_ports
  flock -u 9
  exec 9>&-
  # Run in this terminal so you can see it and stop it.
  exec "$PY" -u app.py --no-browser
fi

if ! flock -n 9; then
  flock -w 30 9 || {
    if listening; then
      echo "Reason Analyzer is already running at http://127.0.0.1:${PORT}/"
      say_ports
      exit 0
    fi
    echo "The page is still starting. Wait a moment, then refresh."
    exit 0
  }
fi

if listening; then
  echo "Reason Analyzer is already running at http://127.0.0.1:${PORT}/"
  say_ports
  exit 0
fi

# Give the Codespace a moment to watch for the new port, then start in this
# terminal so errors show up here. --no-browser: the preview opens the page.
if [[ -n "${CODESPACES:-}" ]]; then
  sleep 2
  if listening; then
    echo "Reason Analyzer is already running at http://127.0.0.1:${PORT}/"
    say_ports
    exit 0
  fi
fi
say_ports
flock -u 9
exec 9>&-
# python -u: the real error is written to this terminal as soon as it happens.
exec "$PY" -u app.py --no-browser
