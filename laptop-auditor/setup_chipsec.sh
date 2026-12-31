#!/usr/bin/env bash
# Opt-in. chipsec goes into its own venv. It can hang a machine: run only on your own, backed-up hardware.
# Intel before 12th Gen may need the chipsec1 branch: https://github.com/chipsec/chipsec
set -eu
cd "$(dirname "$0")"
if [ "${1:-}" != "--i-understand-it-can-hang" ]; then
  echo "Usage: bash $0 --i-understand-it-can-hang" >&2
  exit 1
fi
python3 -m venv Audit/tools/chipsec-venv
Audit/tools/chipsec-venv/bin/pip install chipsec
echo "[OK] ab: bash run.sh --unsafe-firmware-audit"
