#!/usr/bin/env bash
set -euo pipefail

SCRIPTS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPTS_DIR/.." && pwd)"
PYTHON_DIR="$REPO_DIR/agent-server-py"
cd "$PYTHON_DIR"

PID_FILE="$REPO_DIR/.agent-demo.pid"
LOG_DIR="$REPO_DIR/logs"
LOG_FILE="$LOG_DIR/server.log"

load_env_value() {
  local key="$1"
  local default="$2"
  if [[ -f "$REPO_DIR/.env" ]]; then
    local value
    value="$(grep -E "^${key}=" "$REPO_DIR/.env" | tail -1 | cut -d= -f2- | tr -d '\r' | sed -e 's/^["'\'' ]*//' -e 's/["'\'' ]*$//')"
    if [[ -n "$value" ]]; then
      echo "$value"
      return
    fi
  fi
  echo "$default"
}

PORT="$(load_env_value PORT 8888)"
HOST="$(load_env_value HOST 0.0.0.0)"

is_running() {
  lsof -ti :"$PORT" >/dev/null 2>&1
}

stop_server() {
  local pids
  pids="$(lsof -ti :"$PORT" 2>/dev/null || true)"
  if [[ -n "$pids" ]]; then
    echo "Stopping agent-demo on port ${PORT}..."
    # shellcheck disable=SC2086
    kill $pids 2>/dev/null || true
    sleep 1
  fi
  rm -f "$PID_FILE"
}

ensure_venv() {
  if [[ ! -d "$REPO_DIR/.venv" ]]; then
    echo "Error: .venv not found."
    echo "Create it with: ./scripts/install.sh"
    exit 1
  fi
  # shellcheck disable=SC1091
  source "$REPO_DIR/.venv/bin/activate"
}

start_server() {
  if is_running; then
    echo "agent-demo is already running on port ${PORT}."
    echo "Web UI: http://localhost:${PORT}/ui"
    exit 0
  fi

  ensure_venv
  pip install -e "$PYTHON_DIR" -q
  mkdir -p "$LOG_DIR"

  echo "Starting agent-demo on ${HOST}:${PORT}..."
  nohup uvicorn agent_demo.main:app --host "$HOST" --port "$PORT" >>"$LOG_FILE" 2>&1 &
  echo $! >"$PID_FILE"

  for _ in $(seq 1 20); do
    if curl -fsS "http://127.0.0.1:${PORT}/ui" >/dev/null 2>&1; then
      echo "Started: http://localhost:${PORT}/ui"
      echo "Logs: ${LOG_FILE}"
      return 0
    fi
    sleep 0.5
  done

  echo "Server process started, but health check timed out."
  echo "Check logs: ${LOG_FILE}"
}

restart_server() {
  stop_server
  start_server
}

show_status() {
  if is_running; then
    echo "Running on port ${PORT}"
    echo "Web UI: http://localhost:${PORT}/ui"
    echo "API:    http://localhost:${PORT}/v1"
  else
    echo "Not running (port ${PORT})"
    exit 1
  fi
}

usage() {
  cat <<EOF
Usage: $(basename "$0") {start|restart|stop|status}

  start    Start server if not already running
  restart  Stop then start server (reload code via pip install -e .)
  stop     Stop server on configured PORT
  status   Show running status
EOF
}

case "${1:-restart}" in
  start)
    start_server
    ;;
  restart)
    restart_server
    ;;
  stop)
    stop_server
    echo "Stopped."
    ;;
  status)
    show_status
    ;;
  -h | --help | help)
    usage
    ;;
  *)
    usage
    exit 1
    ;;
esac
