#!/usr/bin/env bash
# 1) click wale manual test  2) auto audit  3) auto nateeja PASS/FAIL window
set -u
cd "$(dirname "$0")" || exit 1
# a fresh live boot has no packages yet: put them back before asking anything
python3 -c "import tkinter, fpdf, uharfbuzz" 2>/dev/null || bash setup.sh --no-models
mode="$(python3 Audit/audit.py --detect-mode 2>/dev/null | tail -1)"
[ "$mode" = "desktop" ] || mode=laptop
python3 Audit/manual_gui.py --mode "$mode" || echo "Manual window nahi khuli"
bash run.sh --auto --urdu --deep-tools && python3 Audit/manual_gui.py --show-auto
sync
