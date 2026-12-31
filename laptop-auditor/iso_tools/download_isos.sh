#!/usr/bin/env bash
# Usage: bash iso_tools/download_isos.sh <USB folder> [memtest systemrescue rescuezilla shredos]
set -u
DRY=0
if [ "${1:-}" = "--dry-run" ]; then DRY=1; shift; fi
dest="${1:-}"
[ -d "$dest" ] || { echo "Usage: bash $0 <USB folder> [names...]" >&2; exit 1; }
shift
[ "$#" -gt 0 ] || set -- memtest systemrescue rescuezilla shredos
mkdir -p "$dest/ISOs"
cd "$dest/ISOs" || exit 1
check() { echo "$1  $2" | sha256sum -c --quiet 2>/dev/null; }
get() { # url file sha256
  if [ -z "$3" ]; then echo "[KAMI] $2: checksum nahi mila"; return 1; fi
  [ "$DRY" -eq 1 ] && { echo "[DRY] $1 sha256=$3"; return 0; }
  check "$3" "$2" && { echo "[OK] $2"; return 0; }
  wget -c -q --show-progress -O "$2.part" "$1" || return 1
  if check "$3" "$2.part"; then mv "$2.part" "$2" && echo "[OK] $2"; else rm -f "$2.part"; echo "[KHARAB] $2"; return 1; fi
}
published() { wget -qO- "$1" | tr -d '\r' | awk -v f="$2" '($2==f || $2=="*"f) && length($1)==64 {print $1; exit}'; }
for name in "$@"; do
  case "$name" in
    memtest)
      f=mt86plus_9.00_x86_64.iso.zip
      get "https://memtest.org/download/v9.00/$f" "$f" "$(published https://memtest.org/download/v9.00/sha256sum.txt "$f")" &&
        { [ "$DRY" -eq 1 ] || python3 -m zipfile -e "$f" .; }
      ;;
    systemrescue)
      f=systemrescue-13.04-amd64.iso
      get "https://fastly-cdn.system-rescue.org/releases/13.04/$f" "$f" "$(published "https://www.system-rescue.org/releases/13.04/$f.sha256" "$f")"
      ;;
    rescuezilla)
      f=rescuezilla-2.6.2-64bit.resolute.iso
      get "https://github.com/rescuezilla/rescuezilla/releases/download/2.6.2/$f" "$f" 20dfdad31d3da56b8dd3978159721f19071916f65e123003a850fdecec85ae3f
      ;;
    shredos)
      f=shredos-2025.11_32_x86-64_v0.43.1_20261010.iso
      get "https://github.com/PartialVolume/shredos.x86_64/releases/download/v2025.11_32_x86-64_0.43.1/$f" "$f" d0ffb8d7b346289db93094dbf1d2a64692b7f7cb179cc1ca76b74fdffbac1414
      ;;
    *) echo "Na-maloom: $name" ;;
  esac
done
sync
