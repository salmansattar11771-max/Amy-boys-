#!/usr/bin/env bash
# =============================================================================
# run.sh - GHAZI & LUQMAN Forensic Auditor Pro (single command)
#
#   Ventoy USB se boot > Try Ubuntu > Terminal:
#       cd /media/ubuntu/VENTOY/ && bash run.sh
#
# Works on laptops AND desktops (auto-detected, you can override at the start).
# Fully automatic (no questions):   bash run.sh --auto
# Steps:  1 Screen  2 Keyboard+Trackpad  3 Speaker/Mic/Webcam/Fingerprint
#         4 Manual checklist  5 Photo proof  6 Audit + PDF + QR + shutdown option
# Skip a step: press Enter at the "Skip" prompt. Stress test length: STRESS_SECS=60 bash run.sh
# =============================================================================
set -u

# --soak N : N MINUTES ka CPU+RAM test (seconds nahi). --lock-check : Autopilot/MDM.
# --auto : no questions at all. Only what the software can read by itself (serials, SSD, battery,
# CPU, RAM, heat, BIOS, display, charger ...). Physical checks and claims are left out of the score.
AUTO=0
CHECKS=0
MANUAL_FLAG=()
EXTRA=()
while [ "$#" -gt 0 ]; do
  case "$1" in
    --auto | -a) AUTO=1 ;;
    --checks) CHECKS=1 ;;
    --cli-manual) CHECKS=1 MANUAL_FLAG=(--cli) ;;
    --skip-manual | --non-interactive | --no-interactive) AUTO=1 CHECKS=0 ;;
    --ram-deep) EXTRA+=(--ram-deep) ;;
    --gpu) EXTRA+=(--gpu) ;;
    --vram) EXTRA+=(--vram) ;;
    --deep-tools | --bench | --unsafe-firmware-audit) EXTRA+=("$1") ;;
    --bios-dump)
      EXTRA+=("$1" "$(realpath "${2:-}")")
      shift
      ;;
    --urdu | --vkmark | --gpu-burn | --adb) EXTRA+=("$1") ;;
    --computrace | --sync-url)
      EXTRA+=("$1" "${2:-}")
      shift
      ;;
    --net-peer)
      EXTRA+=(--net-peer "${2:-}")
      shift
      ;;
    --lock-check) EXTRA+=(--lock-check) ;;
    --soak)
      EXTRA+=(--soak "${2:-10}")
      shift
      ;;
    --compare)
      EXTRA+=(--compare "$(realpath "${2:-}")")
      shift
      ;;
  esac
  shift
done

BASE="${AUDIT_BASE:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
AUDIT="$BASE/Audit"
REPORTS_ROOT="$BASE/Reports"
# every audit gets its own folder, so photos / reports of different machines never overwrite each other
REPORTS="$REPORTS_ROOT/$(date +%Y%m%d_%H%M%S)"
WORK="$(mktemp -d)"
mkdir -p "$REPORTS"

# env.sh is written by setup.sh (OLLAMA_MODELS path, AUDIT_MODEL)
if [ -f "$AUDIT/env.sh" ]; then
  # shellcheck source=/dev/null
  . "$AUDIT/env.sh"
fi

say() { printf '\n\033[1;36m%s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m%s\033[0m\n' "$*"; }

# ask_yn "question" -> exit status 0 = Haan, 1 = Nahi
ask_yn() {
  local a
  while true; do
    read -r -p "$1 (h=Haan / n=Nahi): " a || return 1
    case "${a,,}" in
      h | haan | han | y | yes) return 0 ;;
      n | nahi | nahin | no) return 1 ;;
    esac
  done
}

# ask_skip "title" -> 0 = run the step, 1 = skip it
ask_skip() {
  local a
  read -r -p "$1 - shuru karne ke liye Enter dabayen (skip karne ke liye 's' likhen): " a || return 1
  [ "${a,,}" != "s" ]
}

has_screen() { [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; }

# ---- sanity checks ----------------------------------------------------------
say "=== GHAZI & LUQMAN  |  Forensic Auditor Pro (Laptop + Desktop) ==="
need_setup() {
  local t
  for t in python3 dmidecode smartctl ffmpeg tesseract qrencode; do
    command -v "$t" >/dev/null 2>&1 || return 0
  done
  python3 -c "import fpdf, uharfbuzz, qrcode, PIL, Evtx, Registry" >/dev/null 2>&1 || return 0
  if [ "$CHECKS" -eq 1 ]; then python3 -c "import tkinter" >/dev/null 2>&1 || return 0; fi
  return 1
}
if need_setup; then
  warn "Kuch zaroori cheezein is boot me install nahi hain (live Ubuntu har baar saaf hota hai)."
  warn "USB ke cache se wapis lag jayengi, internet ki zaroorat nahi."
  if [ "$AUTO" -eq 1 ] || ask_yn "Abhi setup.sh chalayen?"; then
    bash "$BASE/setup.sh" --no-models
    if [ -f "$AUDIT/env.sh" ]; then
      # shellcheck source=/dev/null
      . "$AUDIT/env.sh"
    fi
  else
    exit 1
  fi
fi
# in the live session sudo needs no password: check that silently first, so nothing is asked
sudo -n true 2>/dev/null || sudo -v 2>/dev/null || sudo true || {
  warn "sudo chahiye (dmidecode / smartctl ke liye)"
  exit 1
}

# ---- machine type: laptop or desktop ---------------------------------------
mode="$(python3 "$AUDIT/audit.py" --detect-mode 2>/dev/null | tail -1)"
[ "$mode" = "desktop" ] || mode="laptop"
say "Machine ki qisam (auto): $mode"
mode_in=""
[ "$AUTO" -eq 1 ] || read -r -p "Galat ho to chunen: 1 = Laptop, 2 = Desktop (Enter = theek hai): " mode_in
case "$mode_in" in
  1) mode="laptop" ;;
  2) mode="desktop" ;;
esac
kb_flag=()
av_flag=()
if [ "$mode" = "desktop" ]; then
  kb_flag=(--desktop)
  av_flag=(--desktop)
fi

# ---- Step 1: screen ---------------------------------------------------------
say "STEP 1/6: SCREEN TEST (5 rang, har rang 3 second)"
if [ "$AUTO" -eq 0 ] && has_screen && ask_skip "Screen test"; then
  python3 "$AUDIT/hwtests.py" screen --out "$WORK/screen.json"
else
  warn "Step 1 skip hua"
fi

# ---- Step 2: keyboard + trackpad -------------------------------------------
say "STEP 2/6: KEYBOARD + TRACKPAD TEST"
if [ "$AUTO" -eq 0 ] && has_screen && ask_skip "Keyboard/Trackpad test"; then
  python3 "$AUDIT/hwtests.py" keyboard --out "$WORK/keyboard.json" "${kb_flag[@]}"
else
  warn "Step 2 skip hua"
fi

# ---- Step 3: speaker, mic, webcam, fingerprint ------------------------------
say "STEP 3/6: SPEAKER + MIC + WEBCAM + FINGERPRINT"
if [ "$AUTO" -eq 0 ] && ask_skip "Audio/Video test"; then
  python3 "$AUDIT/hwtests.py" av --out "$WORK/av.json" "${av_flag[@]}"
else
  warn "Step 3 skip hua"
fi

say "STEP 3b/6: USB PORTS KA ASLI TEST (optional, doosri pendrive chahiye)"
if [ "$AUTO" -eq 0 ] && ask_skip "USB ports test"; then
  python3 "$AUDIT/hwtests.py" usb --out "$WORK/usb.json"
else
  warn "USB test skip hua"
fi

# ---- Step 4: manual physical checklist --------------------------------------
say "STEP 4/6: MANUAL PHYSICAL CHECKLIST (Haan / Nahi)"
if [ "$AUTO" -eq 1 ]; then
  echo "Auto mode: sawal nahi puchhe jayenge (sirf software ka khud nikala hua data)."
  ans=("" "" "" "" "" "" "")
  cond_in=""
  claimed_year=""
  asking_price=""
  base_price=""
  charger_watt=""
  required_watt=""
  sticker_serial=""
else
if [ "$mode" = "desktop" ]; then
  questions=(
    "1. Case par dent / zang / toot phoot hai?"
    "2. Case ke screws ya seal khule hue lagte hain (pehle khola gaya)?"
    "3. Power supply se jalne ki boo / bhinbhinahat / chingari?"
    "4. Aage ya peeche ki koi USB / audio / video port dheeli ya kharab hai?"
    "5. Fans (CPU / case) se ajeeb awaz aa rahi hai?"
    "6. Screen / monitor (All-in-One ho to) me line, dhabba ya roshni leak?"
    "7. Andar bohat dhool, gandgi ya paani / zang ke nishan?"
  )
else
  questions=(
    "1. Body par scratch / dent hai?"
    "2. Hinges dheelay / awaz karte hain?"
    "3. Bottom ke screws par sticker phata hua hai? (Matlab laptop khula hua hai)"
    "4. Charger ki wire kati hui / joint lagi hui hai?"
    "5. Keyboard ke koi button dabane me sakht hain?"
    "6. Screen ke kinaron par halki roshni leak ho rahi hai?"
    "7. Fan se ajeeb awaz aa rahi hai?"
  )
fi
ans=()
for q in "${questions[@]}"; do
  if ask_yn "$q"; then ans+=(1); else ans+=(0); fi
done

echo
echo "Ab dukandaar ke daway aur kuch maloomat (jo nahi pata, sirf Enter dabayen):"
read -r -p "Dukandaar kehta hai laptop: 1 = Naya, 2 = Used, Enter = pata nahi: " cond_in
read -r -p "Dukandaar ke mutabiq laptop kis saal ka hai? (jaise 2023): " claimed_year
read -r -p "Dukandaar kitni qeemat maang raha hai? (Rs): " asking_price
read -r -p "Is model ki BEHTREEN halat me market qeemat? (Rs, OLX/dukan se): " base_price
charger_watt=""
required_watt=""
if [ "$mode" = "laptop" ]; then
  read -r -p "Charger ke label par kitne Watt likha hai? (jaise 65): " charger_watt
  read -r -p "Laptop ko kitne Watt ka charger chahiye? (laptop ke neeche sticker/spec): " required_watt
fi
read -r -p "Machine par sticker me Serial Number kya likha hai? (nahi hai to Enter): " sticker_serial

fi

A1="${ans[0]}" A2="${ans[1]}" A3="${ans[2]}" A4="${ans[3]}" A5="${ans[4]}" A6="${ans[5]}" A7="${ans[6]}" \
  COND="$cond_in" CYEAR="$claimed_year" ASK="$asking_price" BASE_P="$base_price" CW="$charger_watt" \
  RW="$required_watt" STICKER="$sticker_serial" \
  python3 - "$WORK/manual.json" <<'PY'
import json, os, sys

def num(key):
    v = os.environ.get(key, "").replace(",", "").strip()
    try:
        return float(v) if "." in v else int(v)
    except ValueError:
        return None

cond = {"1": "new", "2": "used"}.get(os.environ.get("COND", "").strip(), "")
data = {
    "answers": {"q%d" % i: (None if os.environ.get("A%d" % i, "") == "" else os.environ.get("A%d" % i) == "1")
                for i in range(1, 8)},
    "claimed_condition": cond,
    "claimed_year": num("CYEAR"),
    "asking_price": num("ASK"),
    "base_price": num("BASE_P"),
    "charger_watt": num("CW"),
    "required_watt": num("RW"),
    "sticker_serial": os.environ.get("STICKER", "").strip(),
}
with open(sys.argv[1], "w", encoding="utf-8") as fh:
    json.dump(data, fh, ensure_ascii=False, indent=2)
PY

# ---- Step 5: photo proof ----------------------------------------------------
say "STEP 5/6: PHOTO PROOF (4 tasveerein)"
if [ "$AUTO" -eq 0 ]; then
echo "Phone se tasveer USB cable / Bluetooth / pendrive ke zariye is laptop par lein,"
echo "ya Reports folder me seedha copy kar den: $REPORTS"
bottom_label="Neeche ki (Bottom)"
[ "$mode" = "desktop" ] && bottom_label="Case ke andar ki (Inside)"
for pair in "Front:Samne ki (Front)" "Back:Peeche ki (Back)" "Bottom:$bottom_label" "Serial:Serial Sticker ki"; do
  key="${pair%%:*}"
  label="${pair#*:}"
  dest="$REPORTS/Photo_${key}.jpg"
  if [ -f "$dest" ]; then
    echo "$label tasveer pehle se mojood hai: $dest"
    continue
  fi
  read -r -p "$label tasveer ka path (drag-drop ya likhen; Enter = skip): " src
  src="${src//\'/}"
  if [ -n "$src" ] && [ -f "$src" ]; then
    python3 "$AUDIT/hwtests.py" photo "$src" "$dest" || warn "Tasveer save nahi hui"
  elif [ -n "$src" ]; then
    warn "File nahi mili: $src"
  fi
done
else
  warn "Step 5 skip hua (auto mode; Photos/ folder ki tasveerein khud uthayi jati hain)"
fi

# ---- Photos dropped into the Photos/ folder of the USB (from phone or PC) are picked up by name ----
if [ -d "$BASE/Photos" ]; then
  for f in "$BASE/Photos"/*; do
    [ -f "$f" ] || continue
    n="$(basename "$f")"
    n="${n,,}"
    case "$n" in
      *front*) k=Front ;;
      *back*) k=Back ;;
      *bottom* | *under* | *neeche*) k=Bottom ;;
      *serial* | *sticker* | *label*) k=Serial ;;
      *) continue ;;
    esac
    python3 "$AUDIT/hwtests.py" photo "$f" "$REPORTS/Photo_${k}.jpg" >/dev/null 2>&1 &&
      echo "Photos/ se mili: $(basename "$f") -> Photo_${k}.jpg"
  done
fi

# ---- Automatic tests (no person needed): speaker+mic loopback, webcam via ffmpeg, keyboard/touchpad devices ----
say "AUTO TESTS: speaker + mic (khud sunta hai), webcam (ffmpeg), keyboard/touchpad devices"
echo "Kamre me shanti rakhen, 10 second laggenge. Laptop ki awaz tez baje gi."
python3 "$AUDIT/autotests.py" --out "$WORK/auto.json" --img-dir "$REPORTS" "${av_flag[@]}" ||
  warn "Auto tests poore nahi chale (koi masla nahi, baqi audit chalega)"

# ---- Step 6: audit + PDF + QR ----------------------------------------------
say "STEP 6/6: AUDIT, REPORT, PDF aur QR CODE"
hw_args=()
for f in auto screen keyboard av usb; do
  [ -f "$WORK/$f.json" ] && hw_args+=(--hw "$WORK/$f.json")
done

python3 "$AUDIT/audit.py" --out "$REPORTS" --manual "$WORK/manual.json" --mode "$mode" --photos "$REPORTS" --history "$REPORTS_ROOT/history.csv" "${hw_args[@]}" \
  --stress-secs "${STRESS_SECS:-90}" || {
  warn "audit.py me masla aaya"
  exit 1
}
python3 "$AUDIT/extras.py" "$REPORTS" "${EXTRA[@]}" || warn "izafi checks nahi chale"
if [ "$AUTO" -eq 1 ]; then
  say "MANUAL TEST (auto test khatam ho chuke)"
  [ "$CHECKS" -eq 1 ] || MANUAL_FLAG=(--skip)
  python3 "$AUDIT/manual_gui.py" --folder "$REPORTS" --mode "$mode" "${MANUAL_FLAG[@]}" || warn "manual test poora nahi hua"
  python3 "$AUDIT/extras.py" "$REPORTS" --merge-manual || { warn "manual nateeja jod nahi saka: PDF nahi banegi"; exit 1; }
fi
trap sync EXIT   # flush reports to the USB stick: unflushed files show up as 0 bytes after unplugging
python3 "$AUDIT/report_maker.py" --report "$REPORTS/report.json" --out "$REPORTS" --photos "$REPORTS" || {
  warn "PDF nahi ban saka (fonts: sudo apt install fonts-noto-core)"
  exit 1
}
python3 "$AUDIT/extras.py" "$REPORTS" --finalize || warn "signature nahi lagi"

say "TAYYAR! Is machine ki report: $REPORTS"
echo "Tamam machines ka khulasa: $REPORTS_ROOT/history.csv"
ls -1 "$REPORTS"

if [ "$AUTO" -eq 0 ] && ask_yn "Laptop abhi shutdown kar dein?"; then
  sudo poweroff
fi
