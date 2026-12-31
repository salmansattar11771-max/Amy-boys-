#!/usr/bin/env bash
# Optional tools, one at a time so a failure never breaks the core setup. Needs internet once.
set -u
cd "$(dirname "$0")" || exit 1
CACHE=Audit/cache/extra-debs
mkdir -p "$CACHE" Audit/tools
if [ "${1:-}" = "--offline" ]; then   # next boot: put the tools back from the USB
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y --no-download ./"$CACHE"/*.deb
  exit $?
fi
sudo apt-get update -qq
for p in stress-ng s-tui fwupd intel-gpu-tools nvme-cli hw-probe edid-decode binwalk f3; do
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y "$p" >/dev/null 2>&1 && echo "[OK] $p" || echo "[KAMI] $p"
done
fetch() { # url sha256 destination
  [ -f "$3" ] && echo "$2  $3" | sha256sum -c --quiet 2>/dev/null && return 0
  wget -qO "$3.part" "$1" && echo "$2  $3.part" | sha256sum -c --quiet && mv "$3.part" "$3" && return 0
  rm -f "$3.part"
  return 1
}
if fetch https://github.com/ilya-zlobintsev/LACT/releases/download/v0.10.2/lact-headless-0.10.2-0.amd64.ubuntu-2604.deb 2ebd0211b0e081dc57b17d3e55fa464c4845517b92f7b3271c991c7656d3e172 "$CACHE/lact.deb"; then
  sudo apt-get install -y "./$CACHE/lact.deb" >/dev/null 2>&1 && command -v lact >/dev/null && echo "[OK] LACT" || echo "[KAMI] LACT"
fi
if fetch https://github.com/phoronix-test-suite/phoronix-test-suite/releases/download/v10.8.4/phoronix-test-suite_10.8.4_all.deb be81f71fc0382a7725dc88f4a18f013d1c3f6939d440629231d392a11816feca "$CACHE/pts.deb"; then
  sudo apt-get install -y "./$CACHE/pts.deb" >/dev/null 2>&1 && echo "[OK] phoronix" || echo "[KAMI] phoronix"
fi
if fetch https://github.com/LongSoft/UEFITool/releases/download/A72/UEFIExtract_NE_A72_x64_linux.zip cfa9a8ad7b17321007b81254e34cd93755e8ca194b7329b452a35542ae483a7e "$CACHE/uefi.zip"; then
  python3 -m zipfile -e "$CACHE/uefi.zip" Audit/tools && chmod +x Audit/tools/* && echo "[OK] UEFIExtract"
fi
sudo cp -n /var/cache/apt/archives/*.deb "$CACHE"/ 2>/dev/null
if fetch https://github.com/LongSoft/UEFITool/releases/download/A72/UEFIFind_NE_A72_x64_linux.zip 9e0bcb313e535525c7c60b76653c6f95fde5a2176bea24d4a84d53c749894c92 "$CACHE/uefifind.zip"; then
  python3 -m zipfile -e "$CACHE/uefifind.zip" Audit/tools && chmod +x Audit/tools/* && echo "[OK] UEFIFind"
fi
python3 Audit/offline_db.py
python3 Audit/deep.py --fetch
sync
