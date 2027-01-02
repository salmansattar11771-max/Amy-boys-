#!/usr/bin/env bash
# Auto audit -> manual PASS/FAIL checks -> ONE final PDF in the same Reports/<time>/ folder.
cd "$(dirname "$0")" || exit 1
exec bash run.sh --auto --urdu --deep-tools --checks --lock-check "$@"
