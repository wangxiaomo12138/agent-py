#!/usr/bin/env bash
set -euo pipefail

SCRIPTS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPTS_DIR/.." && pwd)"
PYTHON_DIR="$REPO_DIR/agent-server-py"
cd "$REPO_DIR"

VENV_DIR="$REPO_DIR/.venv"
ENV_FILE="$REPO_DIR/.env"
ENV_EXAMPLE="$REPO_DIR/.env.example"
MCP_CONFIG="$PYTHON_DIR/mcp_servers.json"
MCP_EXAMPLE="$PYTHON_DIR/mcp_servers.json.example"
LOG_DIR="$REPO_DIR/logs"

SKIP_BROWSER=0
AUTO_START=0

usage() {
  cat <<EOF
Usage: $(basename "$0") [options]

One-click setup for agent-demo.

Options:
  --no-browser   Skip Playwright Chromium install
  --start        Start server after installation
  -h, --help     Show this help

Examples:
  ./scripts/install.sh
  ./scripts/install.sh --start
  ./scripts/install.sh --no-browser
EOF
}

log() {
  echo "==> $*"
}

die() {
  echo "Error: $*" >&2
  exit 1
}

require_python() {
  if command -v python3 >/dev/null 2>&1; then
    PYTHON=python3
  elif command -v python >/dev/null 2>&1; then
    PYTHON=python
  else
    die "Python 3.11+ is required but not found."
  fi

  local version
  version="$("$PYTHON" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
  local major minor
  major="${version%%.*}"
  minor="${version##*.}"
  if (( major < 3 || (major == 3 && minor < 11) )); then
    die "Python 3.11+ is required (found ${version})."
  fi
}

ensure_layout() {
  mkdir -p "$LOG_DIR" "$REPO_DIR/skills"
  if [[ ! -d "$REPO_DIR/skills" ]]; then
    die "Skills directory missing: $REPO_DIR/skills"
  fi
}

create_venv() {
  if [[ -d "$VENV_DIR" ]]; then
    log "Virtual environment already exists: $VENV_DIR"
  else
    log "Creating virtual environment at $VENV_DIR ..."
    "$PYTHON" -m venv "$VENV_DIR"
  fi
  # shellcheck disable=SC1091
  source "$VENV_DIR/bin/activate"
  python -m pip install --upgrade pip setuptools wheel -q
}

install_dependencies() {
  log "Installing Python dependencies..."
  if [[ -f "$PYTHON_DIR/requirements.txt" ]]; then
    pip install -r "$PYTHON_DIR/requirements.txt" -q
  fi
  log "Installing project (editable)..."
  pip install -e "$PYTHON_DIR" -q
}

install_playwright() {
  if (( SKIP_BROWSER )); then
    log "Skipping Playwright browser install (--no-browser)"
    return
  fi
  log "Installing Playwright Chromium (browser tools)..."
  playwright install chromium
}

init_config_files() {
  if [[ ! -f "$ENV_FILE" ]]; then
    if [[ -f "$ENV_EXAMPLE" ]]; then
      cp "$ENV_EXAMPLE" "$ENV_FILE"
      log "Created $ENV_FILE from .env.example"
    else
      die "Missing $ENV_FILE and $ENV_EXAMPLE"
    fi
  else
    log "Using existing $ENV_FILE"
  fi

  if [[ ! -f "$MCP_CONFIG" ]]; then
    if [[ -f "$MCP_EXAMPLE" ]]; then
      cp "$MCP_EXAMPLE" "$MCP_CONFIG"
      log "Created $MCP_CONFIG from mcp_servers.json.example"
    fi
  fi
}

verify_install() {
  log "Verifying installation..."
  python -c "import agent_demo; print('agent_demo import OK')"
}

print_next_steps() {
  local port
  port="$(grep -E '^PORT=' "$ENV_FILE" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '\r' || true)"
  port="${port:-8888}"

  cat <<EOF

Installation complete.

Directory layout:
  Repo root:   $REPO_DIR
  Python app:  $PYTHON_DIR
  Config:      $ENV_FILE
  Skills:      $REPO_DIR/skills/
  Logs:        $LOG_DIR/

Next steps:
  1. Edit configuration:
       $ENV_FILE
     At minimum, set OPENAI_API_KEY and OPENAI_BASE_URL.

  2. Start the server:
       ./scripts/server.sh start

  3. Open Web UI:
       http://localhost:${port}/ui

  4. API endpoint:
       http://localhost:${port}/v1

Useful commands:
  ./scripts/server.sh status
  ./scripts/server.sh restart
  ./scripts/server.sh stop

EOF
}

for arg in "$@"; do
  case "$arg" in
    --no-browser)
      SKIP_BROWSER=1
      ;;
    --start)
      AUTO_START=1
      ;;
    -h | --help | help)
      usage
      exit 0
      ;;
    *)
      die "Unknown option: $arg (use --help)"
      ;;
  esac
done

log "Repo root:   $REPO_DIR"
log "Python app:  $PYTHON_DIR"
require_python
ensure_layout
create_venv
install_dependencies
install_playwright
init_config_files
verify_install
print_next_steps

if (( AUTO_START )); then
  log "Starting server..."
  "$SCRIPTS_DIR/server.sh" start
fi
