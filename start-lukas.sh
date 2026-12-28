#!/bin/sh
# Sets Lukas up on Linux the first time, then starts him. Needs Python 3.12, PortAudio and espeak-ng.
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
  python3.12 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt || exit 1
fi
cd app && exec ../.venv/bin/python supervisor.py
