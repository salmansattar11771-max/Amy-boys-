# GHAZI & LUQMAN | Forensic Auditor Pro

Bootable USB tool (Ubuntu live + Ventoy) that checks a used or new laptop **or desktop PC** in about 10 minutes
and writes an Urdu report (Markdown + PDF + QR code).

## Usage
1. Copy this folder to the Ventoy USB (`/media/ubuntu/VENTOY/`): `setup.sh`, `run.sh`, `Audit/`.
2. Boot the laptop from the USB > Try Ubuntu > open a terminal.
3. First time only, with internet: `cd /media/ubuntu/VENTOY && bash setup.sh`
   (packages, Ollama and the AI model are cached on the USB for later offline boots).
4. `bash run.sh`  and follow the 6 steps. Reports are saved in `Reports/`.

## Laptop and desktop
The type is detected from the DMI chassis type (fallback: is there a battery?) and you can override it
at the start of `run.sh`. Desktop mode drops battery / charger / trackpad / hinges, uses its own 7
physical questions (case, opened screws, PSU smell, ports, fans, display, dust/water), checks every
internal drive (not just the first), and treats BIOS placeholders ("To be filled by O.E.M.") as a
mild suspicion only, because assembled PCs normally have them. Force it with `--mode desktop|laptop`.

## Checks (what the report covers)
Serial / placeholder / chassis-serial cross-check, CPU consistency and **CPU launch year vs claimed year vs BIOS**,
RAM (mix, size, memtester), SSD/HDD SMART (health, spare, wear, hours, cycles, unsafe shutdowns, **short self-test**,
read speed) on **every internal drive**, battery (health, cycles, status), charger (label watts, **plugged-in but
discharging**), BIOS/board tampering, display EDID (vendor, year, **checksum, native resolution**), GPU, ports/WiFi/
Bluetooth, **real USB port test** (speed per port), heat + throttling, UEFI/Secure Boot/TPM, Windows OEM key,
**previous user data and BSOD crash dumps**, install date vs SSD hours, 7 physical questions, photos.
Every report carries a **SHA-256 fingerprint of the raw data**, and each audit goes in its own folder under
`Reports/` plus one line in `Reports/history.csv` (compare machines later).

## How it decides
Python rules decide OK / SHAK / KHARAB and the 0-100 score. The AI (Ollama) only explains the
result in Urdu and can never change a verdict. If Ollama is missing the report is still created.

## Not 100% certain (shown as "shak", not "jali")
Windows key (OEM key only exists on OEM laptops), charger watt (needs the label values you type),
SSD wipe state, LCD replacement. The report says this at the bottom: it is an estimate, not proof.

## Develop / test without hardware
    pip install -r requirements.txt
    python3 mock_data/make_mocks.py        # fake machines: genuine_new, used_ok, repaired_fraud, desktop_ok, desktop_fraud, desktop_no_battery
    python -m pytest -q
    python Audit/audit.py --no-ai --mock mock_data/repaired_fraud/raw.json \
        --manual mock_data/repaired_fraud/manual.json --out out
    python Audit/report_maker.py --report out/report.json

GitHub Actions runs the same tests on every commit. Optional Telegram alert: add the repo secrets
`TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.
