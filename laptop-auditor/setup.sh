#!/usr/bin/env bash
# =============================================================================
# setup.sh - GHAZI & LUQMAN Forensic Auditor Pro: EK DAFA ka FULL setup
#
#   bash setup.sh            sab kuch download karke USB me hamesha ke liye rakh de
#                            (tez internet par). Jab tak sab poora na ho khud dobara koshish.
#   bash setup.sh --lite     chhota version (~9 GB): ek AI model + ek vision model
#   bash setup.sh --verify   sirf dekho kya kya tayyar hai (kuch download nahi hota)
#
# Is ke baad kisi bhi laptop/desktop par INTERNET KE BAGHAIR chalta hai:
#   Audit/cache/debs           apt packages (ffmpeg, tesseract, smartctl ...)
#   Audit/cache/wheels         python packages
#   Audit/cache/ollama         Ollama program (CPU build)
#   Audit/cache/ollama_models  AI models: text (qwen3:4b, qwen3:8b) + vision (qwen3-vl:2b, qwen3-vl:4b)
#
# Live Ubuntu apna disk RAM me rakhta hai, isliye bhaari cheezein USB me jati hain.
# =============================================================================
set -u

BASE="${AUDIT_BASE:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
AUDIT="$BASE/Audit"
CACHE="$AUDIT/cache"
mkdir -p "$AUDIT" "$BASE/Reports" "$BASE/Photos" "$CACHE/debs" "$CACHE/wheels" "$CACHE/ollama_models"

LITE=0
NO_MODELS=0
FULL=0
VERIFY_ONLY=0
for arg in "$@"; do
  case "$arg" in
    --lite) LITE=1 ;;
    --full) FULL=1 ;;
    --no-models) NO_MODELS=1 ;;
    --verify) VERIFY_ONLY=1 ;;
  esac
done

say() { printf '\n\033[1;36m== %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m%s\033[0m\n' "$*"; }

# Internet check that does not depend on one tool (a fresh live Ubuntu may lack curl, or https may be filtered)
internet_ok() {
  ping -c 1 -W 5 archive.ubuntu.com >/dev/null 2>&1 && return 0
  curl -fsI --max-time 15 http://archive.ubuntu.com >/dev/null 2>&1 && return 0
  wget -q --spider --timeout=15 http://archive.ubuntu.com 2>/dev/null && return 0
  python3 -c "import urllib.request; urllib.request.urlopen('http://archive.ubuntu.com', timeout=15)" >/dev/null 2>&1
}

# 8 GB class machines cannot run the 8b model: choose the small set unless --full is given
ram_kb=$(awk '/MemTotal/ {print $2}' /proc/meminfo)
if [ "$FULL" -eq 0 ] && [ "${ram_kb:-0}" -lt 12000000 ]; then LITE=1; fi

# ---- what to install -----------------------------------------------------------
if [ "$LITE" -eq 1 ]; then
  TEXT_MODELS=(qwen3:4b)
  VISION_MODELS=(qwen3-vl:2b)
  NEED_GB=9
else
  TEXT_MODELS=(qwen3:4b qwen3:8b)        # 3b for small-RAM machines, 8b when the machine has 16 GB class RAM
  VISION_MODELS=(qwen3-vl:2b qwen3-vl:4b) # moondream = light backup when RAM is short
  NEED_GB=16
fi
# The text model is chosen at RUN time from the RAM of the machine being tested (audit.py).

APT_PKGS=(dmidecode smartmontools nvme-cli stress-ng lm-sensors python3 python3-pip python3-tk python3-pil python3-pil.imagetk
  ethtool iperf3 f3 glmark2 vkmark nwipe upower xinput libinput-tools pciutils usbutils net-tools qrencode alsa-utils pulseaudio-utils ffmpeg memtester
  mesa-utils x11-xserver-utils rfkill binutils ntfs-3g mokutil fonts-noto-core fonts-dejavu-core curl zstd
  tesseract-ocr tesseract-ocr-eng)
PY_WHEELS=(fpdf2 uharfbuzz qrcode defusedxml fonttools python-evtx python-registry hexdump enum-compat unicodecsv)       # Pillow comes from apt (python3-pil)
# Long timeouts and many retries: a slow or dropping connection must not make a part "fail"
APT_OPTS=(-o Acquire::Retries=10 -o Acquire::http::Timeout=300 -o Acquire::https::Timeout=300)
PIP_OPTS=(--break-system-packages --retries 15 --timeout 300)

OLLAMA_DIR="$CACHE/ollama"
export PATH="$OLLAMA_DIR/bin:$PATH"
export OLLAMA_MODELS="$CACHE/ollama_models"

have() { local c; for c in "$@"; do command -v "$c" >/dev/null 2>&1 || return 1; done; }
apt_missing() { local p; for p in "${APT_PKGS[@]}"; do dpkg -s "$p" >/dev/null 2>&1 || return 0; done; return 1; }
py_ok() { python3 -c "import fpdf, uharfbuzz, qrcode, PIL, tkinter, Evtx, Registry" >/dev/null 2>&1; }
ollama_complete() { [ -x "$OLLAMA_DIR/bin/ollama" ] && [ -d "$OLLAMA_DIR/lib/ollama" ]; }
server_up() { curl -fs http://127.0.0.1:11434/api/tags >/dev/null 2>&1; }
model_present() { ollama list 2>/dev/null | grep -q "^$1"; }

# ---- 1. apt packages -----------------------------------------------------------
step_apt() {
  say "1/5 apt packages (USB cache pehle, phir internet)"
  apt_missing || { echo "sab apt packages pehle se maujood hain"; return 0; }
  if ls "$CACHE"/debs/*.deb >/dev/null 2>&1; then
    echo "USB cache se install ho raha hai (internet ki zaroorat nahi) ..."
    # only packages that are not installed yet: cached files never upgrade util-linux, mount etc.
    local f new=()
    for f in "$CACHE"/debs/*.deb; do
      dpkg -s "$(dpkg-deb -f "$f" Package)" >/dev/null 2>&1 || new+=("$f")
    done
    if [ "${#new[@]}" -gt 0 ]; then
      sudo DEBIAN_FRONTEND=noninteractive apt-get install -y --no-download "${new[@]}" >/dev/null 2>&1 ||
        sudo DEBIAN_FRONTEND=noninteractive dpkg -i "${new[@]}" >/dev/null 2>&1
    fi
    # a partial cache must not leave apt broken for everything that follows
    sudo DEBIAN_FRONTEND=noninteractive apt-get --fix-broken install -y --no-download >/dev/null 2>&1
  fi
  apt_missing || return 0
  if internet_ok; then
    sudo DEBIAN_FRONTEND=noninteractive apt-get "${APT_OPTS[@]}" --fix-broken install -y --no-upgrade
    sudo add-apt-repository -y universe >/dev/null 2>&1
    sudo DEBIAN_FRONTEND=noninteractive apt-get "${APT_OPTS[@]}" update
    if ! sudo DEBIAN_FRONTEND=noninteractive apt-get "${APT_OPTS[@]}" install -y --no-upgrade "${APT_PKGS[@]}"; then
      warn "Kuch package ek sath nahi lage: alag alag try ho rahe hain"
      local p
      for p in "${APT_PKGS[@]}"; do
        dpkg -s "$p" >/dev/null 2>&1 || sudo DEBIAN_FRONTEND=noninteractive apt-get "${APT_OPTS[@]}" install -y "$p" || warn "  nahi mila: $p"
      done
    fi
    sudo cp -n /var/cache/apt/archives/*.deb "$CACHE/debs/" 2>/dev/null
    sudo DEBIAN_FRONTEND=noninteractive apt-get clean # live disk is RAM: free it (the .deb files are saved on the USB)
  else
    warn "Internet nahi hai aur USB cache poora nahi: pehle internet ke sath setup.sh chalayen."
  fi
}

# ---- 2. python packages --------------------------------------------------------
step_pip() {
  say "2/5 python packages (USB cache pehle)"
  if py_ok; then echo "python packages pehle se maujood hain"; return 0; fi
  if ls "$CACHE"/wheels/*.whl >/dev/null 2>&1; then
    sudo pip3 install -q "${PIP_OPTS[@]}" --no-index --find-links "$CACHE/wheels" "${PY_WHEELS[@]}" 2>/dev/null
  fi
  py_ok && return 0
  if internet_ok; then
    sudo pip3 install -q "${PIP_OPTS[@]}" --prefer-binary "${PY_WHEELS[@]}" || {
      warn "Wheel nahi mili: compiler laga kar source se bana raha hoon ..."
      sudo DEBIAN_FRONTEND=noninteractive apt-get "${APT_OPTS[@]}" install -y build-essential python3-dev >/dev/null 2>&1
      sudo pip3 install -q "${PIP_OPTS[@]}" "${PY_WHEELS[@]}"
    }
    # keep ready-made wheels on the USB: the next boot needs neither internet nor a compiler
    pip3 wheel -q --retries 15 --timeout 300 --no-deps -w "$CACHE/wheels" "${PY_WHEELS[@]}" >/dev/null 2>&1
  else
    warn "Internet nahi aur wheels cache me nahi."
  fi
}

# ---- 3. sensors ----------------------------------------------------------------
step_sensors() {
  say "3/5 lm-sensors"
  if have sensors-detect; then
    yes | sudo sensors-detect --auto >/dev/null 2>&1 || warn "sensors-detect poora nahi chala (VM me normal hai)"
  fi
}

# ---- 4. Ollama on the USB --------------------------------------------------------
download_resumable() { # url file : resumes after every break, 15 tries, no overall time limit
  local i
  command -v curl >/dev/null 2>&1 || sudo DEBIAN_FRONTEND=noninteractive apt-get install -y curl >/dev/null 2>&1
  for i in $(seq 1 15); do
    if curl -fL -C - --connect-timeout 60 --retry 10 --retry-delay 5 --retry-all-errors --progress-bar -o "$2" "$1"; then
      return 0
    fi
    warn "Download toota (internet), dobara koshish $i/15 ... jo ho chuka wo bachaya jayega"
    sleep 10
  done
  return 1
}

install_ollama_on_usb() {
  local tgz="$CACHE/ollama-linux-amd64.tar.zst"
  mkdir -p "$OLLAMA_DIR"
  sudo rm -rf /usr/local/lib/ollama /usr/local/bin/ollama 2>/dev/null # RAM-disk leftovers
  download_resumable https://ollama.com/download/ollama-linux-amd64.tar.zst "$tgz" || return 1
  if ! zstd -t "$tgz" >/dev/null 2>&1; then
    warn "Ollama ki file adhoori/kharab thi, dobara download hogi"
    rm -f "$tgz"
    return 1
  fi
  zstd -dc "$tgz" | tar -x -C "$OLLAMA_DIR" --exclude='lib/ollama/cuda*' --exclude='lib/ollama/rocm*' || return 1
  rm -f "$tgz"
}

step_ollama() {
  say "4/5 Ollama (USB par)"
  if ollama_complete; then
    echo "Ollama pehle se USB me maujood hai"
  elif internet_ok; then
    install_ollama_on_usb || warn "Ollama adhura raha: dobara koshish hogi"
  else
    warn "Ollama USB cache me nahi aur internet bhi nahi. (AI ke baghair bhi report banti hai.)"
  fi
  if [ -f "$OLLAMA_DIR/bin/ollama" ] && ! "$OLLAMA_DIR/bin/ollama" --version >/dev/null 2>&1; then
    sudo mount -o remount,exec "$(findmnt -no TARGET -T "$CACHE")" 2>/dev/null # USB mounted 'noexec'
  fi
}

# ---- 5. AI models (text + vision) ------------------------------------------------
pull_model() { # name : up to 20 tries; ollama resumes half-downloaded layers by itself
  local m="$1" i
  for i in $(seq 1 20); do
    ollama pull "$m" 2>&1 | tee /tmp/ollama_pull.log
    if [ "${PIPESTATUS[0]}" -eq 0 ]; then return 0; fi
    if grep -q "no key found" /tmp/ollama_pull.log; then
      rm -rf "$HOME/.ollama/id_ed25519" "$HOME/.ollama/id_ed25519.pub"
    fi
    warn "Model '$m' download toota, dobara koshish $i/20 ..."
    sleep 10
  done
  return 1
}

step_models() {
  say "5/5 AI models (text + vision) - ye sab se bada hissa hai"
  ollama_complete || { warn "Ollama tayyar nahi, models skip"; return 0; }
  [ -s "$HOME/.ollama/id_ed25519" ] || rm -f "$HOME/.ollama/id_ed25519" "$HOME/.ollama/id_ed25519.pub"
  if ! server_up; then
    nohup ollama serve >/tmp/ollama.log 2>&1 &
    local _
    for _ in $(seq 1 60); do server_up && break; sleep 1; done
  fi
  local m
  for m in "${TEXT_MODELS[@]}" "${VISION_MODELS[@]}"; do
    if model_present "$m"; then
      echo "model maujood: $m"
    elif internet_ok; then
      pull_model "$m" || warn "Model nahi utra: $m"
    else
      warn "Model $m cache me nahi aur internet bhi nahi."
    fi
  done
}

# ---- final checklist --------------------------------------------------------------
MISSING=0
chk() { # label cmd...
  local label="$1"
  shift
  if "$@" >/dev/null 2>&1; then
    printf '  \033[1;32m[OK]\033[0m    %s\n' "$label"
  else
    printf '  \033[1;31m[KAMI]\033[0m  %s\n' "$label"
    MISSING=$((MISSING + 1))
  fi
}
verify_all() {
  MISSING=0
  say "CHECKLIST: kya kya tayyar hai"
  chk "hardware tools (dmidecode smartctl nvme stress-ng sensors upower lspci lsusb)" have dmidecode smartctl nvme stress-ng sensors upower lspci lsusb
  chk "ffmpeg + audio (aplay arecord): webcam aur speaker/mic ka auto test" have ffmpeg aplay arecord
  chk "tesseract OCR (serial sticker padhne ke liye)" bash -c 'command -v tesseract && tesseract --list-langs 2>&1 | grep -q eng'
  chk "QR (qrencode) + memtester" have qrencode memtester
  chk "python: fpdf2 uharfbuzz qrcode Pillow tkinter" py_ok
  chk "Urdu font (Noto Naskh)" test -f /usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf
  chk "Ollama program (USB par)" ollama_complete
  local m
  for m in "${TEXT_MODELS[@]}"; do chk "AI text model: $m" model_present "$m"; done
  for m in "${VISION_MODELS[@]}"; do chk "AI vision model: $m" model_present "$m"; done
  local free
  free=$(df -P -BG "$BASE" | awk 'NR==2 {gsub("G","",$4); print $4}')
  echo "  USB me khali jagah: ${free:-?} GB   |   cache ka size: $(du -sh "$CACHE" 2>/dev/null | cut -f1)"
}

write_env() {
  cat >"$AUDIT/env.sh" <<ENVEOF
export PATH="$OLLAMA_DIR/bin:\$PATH"
export OLLAMA_MODELS="$CACHE/ollama_models"
ENVEOF
}

# ---- main ---------------------------------------------------------------------------
write_env
if [ "$VERIFY_ONLY" -eq 1 ]; then
  if ollama_complete && ! server_up; then
    nohup ollama serve >/tmp/ollama.log 2>&1 &
    for _ in $(seq 1 30); do server_up && break; sleep 1; done
  fi
  verify_all
  exit 0
fi

free_gb=$(df -P -BG "$BASE" | awk 'NR==2 {gsub("G","",$4); print $4}')
echo "USB me khali jagah: ${free_gb:-?} GB (is setup ko chahiye taqreeban ${NEED_GB} GB)"
if [ "${free_gb:-0}" -lt "$NEED_GB" ] 2>/dev/null; then
  warn "Jagah kam lag rahi hai. Purani cheezein hata dein ya: bash setup.sh --lite"
fi
echo "Model list: text=(${TEXT_MODELS[*]}) vision=(${VISION_MODELS[*]})"

for round in 1 2 3 4 5; do
  step_apt
  step_pip
  step_sensors
  python3 "$AUDIT/deep.py" --fetch || warn "VRAM tool nahi utra"
  step_ollama
  [ "$NO_MODELS" -eq 1 ] || step_models
  verify_all
  [ "$NO_MODELS" -eq 1 ] && break
  [ "$MISSING" -eq 0 ] && break
  if [ "$round" -lt 5 ]; then
    warn "Kuch cheezein baqi hain: dobara koshish (round $((round + 1))/5) ..."
    sleep 10
  fi
done

if [ "$MISSING" -eq 0 ]; then
  say "SAB KUCH TAYYAR. Ab kisi bhi machine par internet ke baghair chalayen:  bash run.sh --auto"
else
  warn "Setup ADHURA: $MISSING cheezein baqi (upar [KAMI] dekhein). Internet theek karke 'bash setup.sh' dobara chalayen,"
  warn "jo download ho chuka wo wahin se aage barhega. (Jo cheezein [OK] hain unse tool abhi bhi chal jata hai.)"
fi
