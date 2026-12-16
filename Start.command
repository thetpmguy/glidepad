#!/bin/sh
set -eu
cd "$(dirname "$0")"
if ! python3 -c 'import tkinter,sys; assert sys.version_info >= (3,11)' 2>/dev/null; then
  echo "Install Python 3.11 or newer with Tk from python.org and reopen Start.command."
  read -r answer
  exit 1
fi
if [ ! -x .venv/bin/python ]; then python3 -m venv .venv; fi
if [ ! -e .venv/glidepad-ready ]; then
  echo "Setting up Glidepad for this folder..."
  .venv/bin/python -m pip install .
  touch .venv/glidepad-ready
fi
exec .venv/bin/python -m glidepad
