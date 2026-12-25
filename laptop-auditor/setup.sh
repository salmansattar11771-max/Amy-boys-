#!/usr/bin/env bash
# =============================================================================
# setup.sh - GHAZI & LUQMAN Forensic Auditor Pro: pehli dafa setup
#
#   cd /media/ubuntu/VENTOY/ && bash setup.sh
#
# Live USB restart par sab bhool jata hai, isliye yeh script sab kuch USB ke
# Audit/cache/ folder me save karti hai. Dobara boot par (internet ke baghair)
# yehi cache se sab wapis install ho jata hai.
#   Audit/cache/debs           apt packages
#   Audit/cache/wheels         python packages
#   Audit/cache/ollama         ollama program (CPU build, runs straight from the USB)
#   Audit/cache/ollama_models  AI model (qwen3:8b ya qwen2.5:3b)
# =============================================================================
set -u

BASE="${AUDIT_BASE:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
AUDIT="$BASE/Audit"
CACHE="$AUDIT/cache"
mkdir -p "$AUDIT" "$BASE/Reports" "$CACHE/debs" "$CACHE/wheels" "$CACHE/bin" "$CACHE/ollama_models"

say() { printf '\n\033[1;36m== %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m%s\033[0m\n' "$*"; }

# Internet check that does not depend on one tool (a fresh live Ubuntu may lack curl, or https may be filtered)
internet_ok() {
  ping -c 1 -W 5 archive.ubuntu.com >/dev/null 2>&1 && return 0
  curl -fsI --max-time 8 http://archive.ubuntu.com >/dev/null 2>&1 && return 0
  wget -q --spider --timeout=8 http://archive.ubuntu.com 2>/dev/null && return 0
  python3 -c "import urllib.request; urllib.request.urlopen('http://archive.ubuntu.com', timeout=8)" >/dev/null 2>&1
}

# Model choice by RAM: 10 GB+ -> qwen3:8b, otherwise the small qwen2.5:3b.
# Override: AUDIT_MODEL=qwen2.5:7b bash setup.sh
ram_gb=$(awk '/MemTotal/ {print int($2/1024/1024)}' /proc/meminfo)
if [ -n "${AUDIT_MODEL:-}" ]; then
  MODEL="$AUDIT_MODEL"
elif [ "$ram_gb" -ge 10 ]; then
  MODEL="qwen3:8b"
else
  MODEL="qwen2.5:3b"
fi
echo "RAM: ${ram_gb} GB  ->  AI model: $MODEL"

APT_PKGS=(dmidecode smartmontools nvme-cli stress-ng lm-sensors python3 python3-pip python3-tk python3-pil
  upower xinput libinput-tools pciutils usbutils net-tools qrencode alsa-utils ffmpeg memtester mesa-utils
  x11-xserver-utils rfkill binutils ntfs-3g mokutil fonts-noto-core fonts-dejavu-core curl zstd
  build-essential python3-dev)   # build tools: only used if a python wheel is missing for a newer Ubuntu/Python
PIP_PKGS=(fpdf2 uharfbuzz qrcode)

# ---- 1. apt packages --------------------------------------------------------
say "1/5 apt packages"
if internet_ok; then
  sudo add-apt-repository -y universe >/dev/null 2>&1
  sudo apt-get update
  sudo apt-get install -y "${APT_PKGS[@]}" || warn "Kuch apt packages install nahi hue"
  # keep the .deb files on the USB for offline use next time
  sudo cp -n /var/cache/apt/archives/*.deb "$CACHE/debs/" 2>/dev/null
  sudo apt-get clean   # the live system's disk is RAM: free the space (the debs are saved on the USB)
else
  warn "Internet nahi mila: pehle WiFi jodein (upar-dayen kone me). USB cache se install ho raha hai"
  if ls "$CACHE"/debs/*.deb >/dev/null 2>&1; then
    sudo apt-get install -y "$CACHE"/debs/*.deb || sudo dpkg -i "$CACHE"/debs/*.deb
  else
    warn "USB cache khali hai. Pehli dafa internet ke sath setup.sh chalana zaroori hai."
  fi
fi

# ---- 2. python packages -----------------------------------------------------
say "2/5 python packages (fpdf2, uharfbuzz, qrcode)"
if internet_ok; then
  pip3 download -q -d "$CACHE/wheels" "${PIP_PKGS[@]}" 2>/dev/null
  sudo pip3 install -q --break-system-packages --prefer-binary "${PIP_PKGS[@]}" ||
    warn "pip install me masla: is error ki screenshot/text bhej den"
else
  sudo pip3 install -q --break-system-packages --no-index --find-links "$CACHE/wheels" "${PIP_PKGS[@]}" ||
    warn "pip offline install nahi hua (cache/wheels khali?)"
fi

# ---- 3. sensors -------------------------------------------------------------
say "3/5 lm-sensors"
yes | sudo sensors-detect --auto >/dev/null 2>&1 || warn "sensors-detect poora nahi chala (VM me normal hai)"

# ---- 4. Ollama --------------------------------------------------------------
# The live system's own disk lives in RAM and is small, so Ollama is installed ON THE USB
# (Audit/cache/ollama), without the big GPU (CUDA/ROCm) libraries. CPU is enough for this tool.
say "4/5 Ollama"
OLLAMA_DIR="$CACHE/ollama"
export PATH="$OLLAMA_DIR/bin:$PATH"

# Resumable download: if the hotspot drops, it continues from where it stopped (up to 8 tries)
download_resumable() { # url file
  local i
  command -v curl >/dev/null 2>&1 || sudo apt-get install -y curl >/dev/null 2>&1
  for i in 1 2 3 4 5 6 7 8; do
    if curl -fL -C - --retry 5 --retry-delay 5 --retry-all-errors --progress-bar -o "$2" "$1"; then
      return 0
    fi
    warn "Download toota (internet), dobara koshish $i/8 ... jo ho chuka wo bachaya jayega"
    sleep 5
  done
  return 1
}

install_ollama_on_usb() {
  local tgz="$CACHE/ollama-linux-amd64.tar.zst"
  mkdir -p "$OLLAMA_DIR"
  # leftovers of an earlier failed install inside the RAM disk would only waste space
  sudo rm -rf /usr/local/lib/ollama /usr/local/bin/ollama 2>/dev/null
  sudo apt-get clean >/dev/null 2>&1
  download_resumable https://ollama.com/download/ollama-linux-amd64.tar.zst "$tgz" || return 1
  if ! zstd -t "$tgz" >/dev/null 2>&1; then
    warn "Download adhoora/kharab tha, dobara kar raha hoon"
    rm -f "$tgz"
    return 1
  fi
  zstd -dc "$tgz" | tar -x -C "$OLLAMA_DIR" --exclude='lib/ollama/cuda*' --exclude='lib/ollama/rocm*' || return 1
  rm -f "$tgz"
}

# ollama is "installed" only when the program AND its libraries are complete
ollama_complete() { [ -x "$OLLAMA_DIR/bin/ollama" ] && [ -d "$OLLAMA_DIR/lib/ollama" ]; }

if ! ollama_complete; then
  if internet_ok; then
    install_ollama_on_usb || warn "Ollama install adhura raha (internet toota?). bash setup.sh dobara chalayen, wahin se aage barhega."
  else
    warn "Ollama install nahi ho saka (internet nahi, USB cache me bhi nahi). AI ke baghair bhi report banegi."
  fi
fi
# some systems mount the USB with 'noexec': allow running programs from it
if [ -f "$OLLAMA_DIR/bin/ollama" ] && ! "$OLLAMA_DIR/bin/ollama" --version >/dev/null 2>&1; then
  sudo mount -o remount,exec "$(findmnt -no TARGET -T "$CACHE")" 2>/dev/null
fi

# models live on the USB, so they survive reboot
export OLLAMA_MODELS="$CACHE/ollama_models"
# an empty/corrupt key file (left by an earlier run that hit "no space") gives "ssh: no key found"
[ -s "$HOME/.ollama/id_ed25519" ] || rm -f "$HOME/.ollama/id_ed25519" "$HOME/.ollama/id_ed25519.pub"

pull_model() {
  local i
  for i in 1 2 3 4 5; do
    ollama pull "$MODEL" 2>&1 | tee /tmp/ollama_pull.log
    if [ "${PIPESTATUS[0]}" -eq 0 ]; then return 0; fi
    if grep -q "no key found" /tmp/ollama_pull.log; then
      rm -rf "$HOME/.ollama/id_ed25519" "$HOME/.ollama/id_ed25519.pub"
    fi
    warn "Model download toota, dobara koshish $i/5 ..."
    sleep 5
  done
  return 1
}

if ollama_complete && command -v ollama >/dev/null 2>&1; then
  if ! curl -fs http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
    nohup ollama serve >/tmp/ollama.log 2>&1 &
    for _ in $(seq 1 30); do
      curl -fs http://127.0.0.1:11434/api/tags >/dev/null 2>&1 && break
      sleep 1
    done
  fi
  if ! ollama list 2>/dev/null | grep -q "^$MODEL"; then
    if internet_ok; then
      pull_model || warn "Model download nahi hua: $MODEL"
    else
      warn "Model $MODEL cache me nahi aur internet bhi nahi."
    fi
  fi
fi

# env.sh is loaded by run.sh
cat >"$AUDIT/env.sh" <<ENVEOF
export PATH="$OLLAMA_DIR/bin:\$PATH"
export OLLAMA_MODELS="$CACHE/ollama_models"
export AUDIT_MODEL="$MODEL"
ENVEOF

# ---- 5. folders -------------------------------------------------------------
say "5/5 folders"
mkdir -p "$BASE/Audit" "$BASE/Reports"
echo "Audit   : $BASE/Audit"
echo "Reports : $BASE/Reports"

if ollama_complete && ollama list 2>/dev/null | grep -q "^$MODEL"; then
  say "Setup mukammal (AI tayyar: $MODEL). Ab chalayen:  bash run.sh"
else
  warn "Setup ADHURA: AI (Ollama / model) abhi tayyar nahi. Internet theek karke 'bash setup.sh' dobara chalayen,"
  warn "jo download ho chuka wo wahin se aage barhega. (Bina AI ke bhi 'bash run.sh' se report ban jati hai.)"
fi
