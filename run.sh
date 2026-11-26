#!/usr/bin/env bash
# One command to run lctool. First run creates .venv and installs dependencies.
#   ./run.sh            start the app at http://127.0.0.1:5050 and open the browser
#   ./run.sh test       run the unit tests
#   ./run.sh check      validate data files and print a summary
#   ./run.sh set K V    change a setting
#   ./run.sh backup     save a backup; ./run.sh restore FILE to restore one
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -x .venv/bin/python ]]; then
  echo "First run: creating .venv ..."
  python3 -m venv .venv
  .venv/bin/pip install --quiet --upgrade pip
fi
if [[ ! -f .venv/.deps-installed || requirements.txt -nt .venv/.deps-installed ]]; then
  .venv/bin/pip install --quiet -r requirements.txt
  touch .venv/.deps-installed
fi

if [[ "${1:-}" == "test" ]]; then
  shift
  exec .venv/bin/python -m pytest "$@"
fi
exec .venv/bin/python -m lctool "$@"
