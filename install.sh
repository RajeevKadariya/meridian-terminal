#!/usr/bin/env bash
# Meridian Terminal installer for Fedora, Ubuntu and other Linux distributions.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="${MERIDIAN_VENV:-$ROOT/.venv}"
PYTHON="${PYTHON:-python3}"

say() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33mwarning:\033[0m %s\n' "$*" >&2; }
die() { printf '\033[1;31merror:\033[0m %s\n' "$*" >&2; exit 1; }

command -v "$PYTHON" >/dev/null 2>&1 || die "python3 not found. Install Python 3.11+ first."

"$PYTHON" - <<'PY' || die "Python 3.11 or newer is required."
import sys
if sys.version_info < (3, 11):
    print(f"found Python {sys.version.split()[0]}")
    raise SystemExit(1)
PY

say "Using $("$PYTHON" --version)"

if [ ! -d "$VENV" ]; then
  say "Creating virtual environment at $VENV"
  "$PYTHON" -m venv "$VENV"
else
  say "Reusing virtual environment at $VENV"
fi

# shellcheck disable=SC1091
. "$VENV/bin/activate"

say "Installing Meridian and dependencies"
python -m pip install --upgrade pip >/dev/null
python -m pip install -e "$ROOT"

mkdir -p "${MERIDIAN_DATA_DIR:-$HOME/.local/share/meridian}"

if [ ! -f "$ROOT/.env" ]; then
  cp "$ROOT/.env.example" "$ROOT/.env"
  say "Created .env from .env.example (Meridian does not load it automatically)."
fi

cat <<EOF

Meridian is installed.

  1. Set a contact address for the SEC User-Agent:
       export MERIDIAN_CONTACT="you@example.com"

  2. Start the terminal:
       . "$VENV/bin/activate"
       meridian

  3. Open http://127.0.0.1:8420

Optional: install the dev/test extras with
       . "$VENV/bin/activate" && pip install -e "$ROOT[dev]" && pytest

EOF
