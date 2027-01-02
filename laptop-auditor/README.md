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


## Automatic mode (no questions)
`bash run.sh --auto` reads everything the software can read by itself, and also runs automatic tests:
speaker + microphone (the laptop plays tones and listens with its own mic), webcam (ffmpeg frame check),
keyboard / touchpad devices (libinput). Photos copied into the `Photos/` folder of the USB (name contains
front / back / bottom / serial) are analysed automatically: the serial sticker is read with tesseract OCR and
compared with the BIOS serial; Front/Back/Bottom go to a local vision model (qwen2.5vl:3b, moondream as the
light backup) which reports scratches, dents, cracks, missing screws, torn seals (an estimate, shown as a warning).
Not possible from inside the machine: dead pixels on its own screen, stiff keys. Those are in the full mode (`bash run.sh`).

## One-time full setup (fast internet) - everything stays on the USB
`bash setup.sh` (or `--lite`, `--verify`). Caches apt packages, python wheels, Ollama (CPU build) and the AI models
(qwen2.5:3b, qwen3:8b, qwen2.5vl:3b, moondream) under `Audit/cache/`; long timeouts, resumable downloads, up to
5 retry rounds, and a final [OK]/[KAMI] checklist. Later boots restore from the USB without internet.
The text model is picked at run time from the RAM of the machine under test (10 GB+ -> qwen3:8b, else qwen2.5:3b).

## Izafi features

- `bash run.sh --auto --ram-deep` (lambi RAM test)
- `bash run.sh --auto --compare Reports/<purana>/Raw_Data.json`
- `python3 Audit/extras.py --verify report.json shop_public.pem`
- Natija `Extras.md` me (score/PDF me shamil nahi). `Audit/keys/` private rakhein; public key buyer ko alag se dein.
- `bash run.sh --auto --soak 15 --lock-check --gpu` (GPU ke liye glmark2 chahiye)
- `python3 Audit/extras.py --fake-check /dev/sdX` (f3 chahiye)
- Har report me `passport.json`, `Passport_QR.png`; `Reports/dashboard.html`
- Drive mitana (data hamesha ke liye khatam): `python3 Audit/extras.py --erase /dev/sdX`
- `bash run.sh --auto --net-peer <ip>` (doosre PC par `iperf3 -s`)
- Izafi flags: `--urdu --vkmark --gpu-burn --computrace enabled|disabled|disabled-permanent --adb --sync-url URL`
- `Reports/fleet_dashboard.html`; `bash ventoy_pcmemtest_helper.sh file.iso <USB>`

## Windows Black Box
Har audit purane Windows ka System event log aur SYSTEM registry read-only parhta hai (hardware errors, blue screen, disk errors, domain join). User files nahi khulti.

## Zaroori wazahat
- `--soak 10` = 10 **minutes** (1-60).
- RAM test ISO: `python3 ventoy_memtest.py memtest.iso <USB folder>`
- `--erase` ke liye sudo lazmi.
- Naye packages (andazan download, Ubuntu 24.04 par napa; asal size farq ho sakta hai): glmark2 6 MB, vkmark 4 MB, stress-ng 3 MB, ethtool/iperf3/f3/nwipe 1 MB se kam kul; python-evtx/registry 1 MB se kam. AI models alag (kai GB).
- USB update wali `tar` command sirf repo ki files likhti hai: `Audit/cache/`, `Audit/keys/`, `Reports/` mehfooz rehte hain.

## Urdu font
Apni `Jameel Noori Nastaleeq.ttf` (aur `...Kasheeda.ttf`) `Audit/fonts/` me rakhein. Yeh font repo me shamil nahi (proprietary). Na ho to Noto Nastaliq Urdu use hota hai.

## Deep layer
- `bash run.sh --auto --urdu --vram` (5 minute VRAM test, Laptop + Desktop)
- Desktop par PSU voltage (agar board sensor de)
- `python3 Audit/deep.py Reports/<folder> --ask` (AI se sawal; model chahiye)
- `python3 ventoy_isos.py` (rescue ISO checklist)

## Optional tools
- AI models: qwen3:4b + qwen3-vl:2b (8 GB), qwen3:8b + qwen3-vl:4b (16 GB+). qwen3-vl ko Ollama 0.12.7+ chahiye.
- `bash build_gpu_burn.sh`, `bash setup_chipsec.sh --i-understand-it-can-hang`
- `python3 iso_tools/shredos_brand.py <USB> --technician NAME`
- `bash get_tools.sh` (ek dafa internet): tools + offline database
- `bash run.sh --auto --deep-tools [--bench] [--bios-dump dump.bin] [--unsafe-firmware-audit]`
- `python3 Audit/fakecheck.py /run/media/ubuntu/USB2` (sirf free space)
- `bash iso_tools/download_isos.sh /run/media/ubuntu/Ventoy`
- Agli boot par tools wapis: `bash get_tools.sh --offline` (asli live boot par abhi test nahi hua)

## AI models aur opt-in scripts
- Lite: `qwen3:4b` + `qwen3-vl:2b`; full me `qwen3:8b` + `qwen3-vl:4b` bhi.
- `bash build_gpu_burn.sh` (sirf NVIDIA + CUDA)
- `bash setup_chipsec.sh --i-understand-it-can-hang`
- `python3 iso_tools/shredos_brand.py <USB> --technician NAAM`

## Manual + Auto
- `bash manual.sh`: click wale PASS/FAIL test (alag report), phir auto audit aur uska nateeja window me.

## Report verify karna

    python3 Audit/verify.py Reports/<waqt>

Reports/ folder share karte waqt: `Webcam_*.jpg` (aap ki tasveer) aur `Raw_Data.json` (serial numbers) na bhejein.
USB nikalne se pehle laptop Shut Down karein.
