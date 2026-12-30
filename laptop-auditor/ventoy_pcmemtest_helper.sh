#!/usr/bin/env bash
# Usage: bash ventoy_pcmemtest_helper.sh <memtest-or-pcmemtest.iso> <Ventoy USB folder>
# ISO khud download karein (memtest.org). Ventoy USB par har ISO ko boot menu me dikhata hai.
set -euo pipefail
if [ "$#" -ne 2 ] || [ ! -f "$1" ] || [ ! -d "$2" ]; then
  echo "Usage: bash $0 <file.iso> <Ventoy folder>" >&2
  exit 1
fi
cp -n -- "$1" "$2/"
echo "Ho gaya. Laptop USB se boot karein aur Ventoy menu me memtest ISO chunein."
