#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
audit.py - Laptop Forensic Auditor Pro

Design:
  1. collect_raw()   -> runs the system commands, returns raw text (a dict)
  2. parse_*()       -> turns raw text into numbers
  3. evaluate()      -> PYTHON RULES decide OK / SHAK / KHARAB (not the AI)
  4. AI (Ollama)     -> only explains the result in Urdu, never changes a verdict
  5. writes Hardware_Report_Ultra.md, report.json, Raw_Data.json

Usage:
  python3 audit.py --out Reports --manual manual.json          (real laptop)
  python3 audit.py --mock mock_data/repaired_fraud/raw.json --no-ai --out out
"""
import argparse
import csv
import datetime
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import safeio

# ----------------------------------------------------------------------------
# Constants
# ----------------------------------------------------------------------------
BRAND_EN = "GHAZI & LUQMAN"
BRAND_UR = "غازی اور لقمان"
PRODUCT_EN = BRAND_EN + " Forensic Auditor Pro"

OK, WARN, BAD, NA = "ok", "warn", "bad", "na"

STATUS_LABEL = {OK: "✅ ٹھیک", WARN: "⚠️ شک", BAD: "❌ جعلی / خراب", NA: "➖ ڈیٹا نہیں ملا"}
STATUS_PLAIN = {OK: "ٹھیک", WARN: "شک", BAD: "جعلی / خراب", NA: "ڈیٹا نہیں ملا"}
RISK_LABEL = {OK: "کم", WARN: "درمیانہ", BAD: "زیادہ", NA: "—"}
LOSS = {OK: 0.0, WARN: 0.5, BAD: 1.0}

# Values BIOS makers leave behind when a board was replaced / not programmed
PLACEHOLDERS = {
    "", "to be filled by o.e.m.", "to be filled", "default string", "none", "not specified",
    "not applicable", "system serial number", "o.e.m.", "oem", "0123456789", "123456789",
    "unknown", "n/a", "base board serial number", "chassis serial number", "0", "00000000",
    "xxxxxxxx", "invalid", "system manufacturer", "system product name", "system version",
    "type2 - board serial number", "default", "serial number",
}

# Companies that make laptop LCD panels (EDID vendor IDs). A panel from these is normal.
PANEL_VENDORS = {
    "BOE", "AUO", "LGD", "SDC", "CMN", "IVO", "CSO", "SHP", "LEN", "SEC", "HSD", "TMA",
    "INL", "NCP", "CPT", "AUS", "MEI", "SAM", "DEL", "HWP", "ACR", "APP", "CMO", "HKC",
    "LPL", "QDS", "TOS", "NVT", "VSC", "PHL", "GSM", "ENG", "BNQ",
}

# Weight of each check inside the 0-100 score
WEIGHTS = {
    "serial": 10, "cpu": 6, "ram": 7, "ssd": 12, "battery": 10, "board": 8, "display": 6,
    "gpu": 4, "ports": 3, "thermal": 8, "osdate": 4, "unsafe": 5, "charger": 8,
    "windows": 3, "mfgdate": 6, "diskspeed": 3, "ramtest": 3, "sticker": 6,
    "screen": 3, "keyboard": 3, "avtest": 3,
    "q1": 2, "q2": 3, "q3": 4, "q4": 3, "q5": 2, "q6": 3, "q7": 3,
}
# A "bad" result on one of these means: do not buy, whatever the score says
CRITICAL = {"serial", "battery", "ssd", "charger", "thermal", "board", "sticker", "ramtest"}


LAPTOP_TYPES = ("laptop", "notebook", "portable", "convertible", "detachable", "sub notebook", "hand held", "tablet")
DESKTOP_TYPES = ("desktop", "tower", "all in one", "mini pc", "space-saving", "lunch box", "server",
                 "pizza box", "small form factor", "stick pc", "low profile")
MODE_NAME = {"laptop": "لیپ ٹاپ", "desktop": "ڈیسک ٹاپ"}
# Checks that make no sense on a desktop are removed from the report (not shown as 'no data')
INAPPLICABLE = {"laptop": set(), "desktop": {"battery", "charger"}}
CRITICAL_DESKTOP = {"ssd", "thermal", "ramtest", "sticker"}
WEIGHTS.update({"ssd2": 6, "ssd3": 4, "ssd4": 4, "selftest": 4, "security": 2, "prevdata": 4, "usbports": 4,
                "inputdev": 3, "photoai": 2})
CRITICAL.add("selftest")
CRITICAL_DESKTOP.add("selftest")

# Year a CPU generation was launched: a machine cannot have been made before its CPU existed
INTEL_GEN_YEAR = {2: 2011, 3: 2012, 4: 2013, 5: 2014, 6: 2015, 7: 2016, 8: 2017, 9: 2018, 10: 2019, 11: 2020,
                  12: 2021, 13: 2022, 14: 2023}
RYZEN_SERIES_YEAR = {1: 2017, 2: 2018, 3: 2019, 4: 2020, 5: 2020, 6: 2022, 7: 2022, 8: 2023, 9: 2024}


def today():
    """Today's date (override with AUDIT_TODAY=YYYY-MM-DD for tests)."""
    env = os.environ.get("AUDIT_TODAY")
    if env:
        return datetime.date.fromisoformat(env)
    return datetime.date.today()


def is_placeholder(value):
    """True if a BIOS/DMI value is empty or a factory placeholder."""
    v = (value or "").strip().lower()
    if v in PLACEHOLDERS or "to be filled" in v or "default string" in v:
        return True
    return bool(re.fullmatch(r"(0+|x+|f+|1234567890?|\.+|-+)", v))


# ----------------------------------------------------------------------------
# Running commands
# ----------------------------------------------------------------------------
SUDO = "" if (hasattr(os, "geteuid") and os.geteuid() == 0) else "sudo "


def sh(cmd, timeout=30):
    """Run a shell command, return stdout text. Never raises."""
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                           timeout=timeout, errors="replace")
        return r.stdout or ""
    except Exception:
        return ""


def internal_disks():
    """Internal whole disks, NVMe first. The live USB stick (usb transport / removable) is skipped,
    otherwise /dev/sda could be the Ventoy stick itself."""
    disks = []
    for line in sh("lsblk -dn -P -o NAME,TYPE,TRAN,RM").splitlines():
        f = dict(re.findall(r'(\w+)="([^"]*)"', line))
        if f.get("TYPE") == "disk" and f.get("TRAN") != "usb" and f.get("RM") != "1":
            disks.append("/dev/" + f["NAME"])
    disks.sort(key=lambda d: (0 if "nvme" in d else 1, d))
    return disks


def find_disk():
    """Main internal disk (first of internal_disks); falls back to /dev/nvme0n1 or /dev/sda."""
    disks = internal_disks()
    if disks:
        return disks[0]
    for dev in ("/dev/nvme0n1", "/dev/sda"):
        if os.path.exists(dev):
            return dev
    return ""


def cur_mhz():
    """Average current CPU MHz from /proc/cpuinfo."""
    vals = [float(x) for x in re.findall(r"cpu MHz\s*:\s*([\d.]+)", sh("cat /proc/cpuinfo"))]
    return round(sum(vals) / len(vals), 1) if vals else None


def read_uevent(pattern):
    """Return the text of the first matching /sys/.../uevent file."""
    for path in sorted(glob.glob(pattern)):
        try:
            with open(path, "r", errors="replace") as fh:
                return fh.read()
        except OSError:
            continue
    return ""


def speed_test(seconds=10):
    """Rough download speed in Mbit/s using a 25 MB test file. None if offline."""
    url = "https://speed.cloudflare.com/__down?bytes=25000000"
    try:
        start = time.time()
        got = 0
        with urllib.request.urlopen(url, timeout=8) as resp:
            while time.time() - start < seconds:
                chunk = resp.read(65536)
                if not chunk:
                    break
                got += len(chunk)
        elapsed = max(time.time() - start, 0.1)
        return round(got * 8 / elapsed / 1e6, 1)
    except Exception:
        return None


def windows_info():
    """Mount the first NTFS partition that holds C:\\Windows (read-only) and look for: install date,
    previous user profiles (data not wiped) and crash dumps (BSOD history). Returns {} if no Windows."""
    for line in sh("lsblk -rno NAME,FSTYPE").splitlines():
        parts = line.split()
        if len(parts) != 2 or parts[1] != "ntfs":
            continue
        tmp = tempfile.mkdtemp()
        sh("%smount -o ro,uid=%d /dev/%s %s" % (SUDO, os.getuid(), parts[0], tmp))
        info = {}
        target = os.path.join(tmp, "Windows", "System32")
        if os.path.isdir(target):
            try:        # registry date only: folder timestamps change with updates and mounts
                import time as _t

                import reinstall
                day = reinstall.install_date(os.path.join(tmp, reinstall.SOFTWARE))
                info["install_epoch"] = int(_t.mktime(day.timetuple()))
            except Exception:
                info["install_epoch"] = None
            skip = {"public", "default", "default user", "all users", "desktop.ini", "defaultuser0"}
            users = os.path.join(tmp, "Users")
            profiles = []
            if os.path.isdir(users):
                for name in os.listdir(users):
                    full = os.path.join(users, name)
                    if os.path.isdir(full) and name.lower() not in skip:
                        profiles.append(os.path.getmtime(full))
            info["profiles"] = len(profiles)
            info["profile_epoch"] = int(max(profiles)) if profiles else None
            dumps = os.path.join(tmp, "Windows", "Minidump")
            info["minidumps"] = len(glob.glob(os.path.join(dumps, "*.dmp"))) if os.path.isdir(dumps) else 0
            if os.path.exists(os.path.join(tmp, "Windows", "MEMORY.DMP")):
                info["minidumps"] += 1
        sh("%sumount %s" % (SUDO, tmp))
        if info:
            return info
    return {}


def msdm_key():
    """Windows OEM key embedded in BIOS (MSDM table). '' if there is none."""
    path = "/sys/firmware/acpi/tables/MSDM"
    if not os.path.exists(path):
        return ""
    try:
        data = subprocess.run((SUDO + "cat " + path).split(), capture_output=True, timeout=10).stdout
    except Exception:
        return ""
    m = re.search(rb"[A-Z0-9]{5}(?:-[A-Z0-9]{5}){4}", data)
    return m.group(0).decode() if m else ""


def collect_raw(stress_secs=90, skip_net=False):
    """Collect every raw command output into one dict (this dict is saved as Raw_Data.json)."""
    raw = {"collected_at": datetime.datetime.now().isoformat(timespec="seconds")}
    raw["dmi_system"] = sh(SUDO + "dmidecode -t system")
    raw["dmi_bios"] = sh(SUDO + "dmidecode -t bios")
    raw["dmi_board"] = sh(SUDO + "dmidecode -t baseboard")
    raw["dmi_memory"] = sh(SUDO + "dmidecode -t memory")
    raw["dmi_chassis"] = sh(SUDO + "dmidecode -t chassis")
    raw["lscpu"] = sh("lscpu")
    raw["cpuinfo_model"] = sh("grep -m1 'model name' /proc/cpuinfo")
    raw["meminfo_kb"] = int((re.findall(r"MemTotal:\s+(\d+)", sh("cat /proc/meminfo")) or ["0"])[0])
    raw["lspci_vga"] = sh("lspci -nn | grep -Ei 'vga|3d controller|display controller'")
    raw["glxinfo"] = sh("glxinfo -B 2>/dev/null | grep -Ei 'renderer|vendor'")
    disk = find_disk()
    raw["disk_dev"] = disk
    raw["smart"] = sh("%ssmartctl -a %s" % (SUDO, disk)) if disk else ""
    raw["nvme_smart"] = sh("%snvme smart-log %s" % (SUDO, disk)) if "nvme" in disk else ""
    raw["lsblk"] = sh("lsblk -dno NAME,MODEL,SERIAL,SIZE,ROTA")
    # other internal drives (desktops often have 2+): SMART only, up to 3 more
    raw["extra_smart"] = [{"dev": d, "smart": sh("%ssmartctl -a %s" % (SUDO, d)),
                           "nvme": sh("%snvme smart-log %s" % (SUDO, d)) if "nvme" in d else ""}
                          for d in internal_disks() if d != disk][:3]
    raw["upower"] = sh("upower -d")
    raw["battery_uevent"] = read_uevent("/sys/class/power_supply/BAT*/uevent")
    raw["ac_uevent"] = read_uevent("/sys/class/power_supply/A*/uevent")
    edids = {}
    for path in glob.glob("/sys/class/drm/*/edid"):
        try:
            with open(path, "rb") as fh:
                data = fh.read()
            if len(data) >= 128:
                edids[os.path.basename(os.path.dirname(path))] = data.hex()
        except OSError:
            pass
    raw["edid_hex"] = edids
    raw["xrandr"] = sh("xrandr --query | head -30")
    raw["lsusb"] = sh("lsusb")
    raw["lsusb_t"] = sh("lsusb -t")
    raw["lspci_all"] = sh("lspci -nn")
    raw["rfkill"] = sh("rfkill list")
    raw["wifi_mbps"] = None if skip_net else speed_test(10)
    raw["msdm_key"] = safeio.redact(msdm_key())
    wi = windows_info()
    raw["os_install_epoch"] = wi.get("install_epoch")
    raw["os_profiles"] = wi.get("profiles")
    raw["os_profile_epoch"] = wi.get("profile_epoch")
    raw["os_minidumps"] = wi.get("minidumps")
    # UEFI / Secure Boot / TPM
    raw["efi"] = os.path.isdir("/sys/firmware/efi")
    raw["secureboot"] = sh("mokutil --sb-state 2>&1").strip()
    raw["tpm"] = bool(glob.glob("/sys/class/tpm/tpm*"))
    # SSD read speed: read-only, 1 GB. Safe, never writes.
    if disk:
        out = sh("%sdd if=%s of=/dev/null bs=1M count=1024 iflag=direct 2>&1" % (SUDO, disk), timeout=180)
        m = re.search(r"([\d.,]+)\s*(MB|GB)/s", out)
        if m:
            val = float(m.group(1).replace(",", "."))
            raw["disk_read_mbps"] = val * (1000 if m.group(2) == "GB" else 1)
    # RAM test (needs memtester); size from free RAM, 1 pass
    raw["ramtest_mb"] = ramtest_mb(sh("cat /proc/meminfo"))
    raw["ramtest"] = sh(SUDO + "memtester %dM 1" % raw["ramtest_mb"], timeout=1200) if raw["ramtest_mb"] else ""
    # SMART short self-test: start now, read the result after the stress test
    if disk:
        sh("%ssmartctl -t short %s" % (SUDO, disk))
    # Heat test: before / during / after load
    raw["sensors_before"] = sh("sensors")
    raw["mhz_before"] = cur_mhz()
    raw["stress_secs"] = stress_secs
    raw["sensors_after"] = ""
    raw["mhz_after"] = None
    try:
        proc = subprocess.Popen(["stress-ng", "--cpu", str(os.cpu_count() or 2), "--timeout",
                                 "%ds" % stress_secs], stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        time.sleep(max(stress_secs - 3, 1))
        raw["sensors_after"] = sh("sensors")
        raw["mhz_after"] = cur_mhz()
        proc.wait(timeout=stress_secs + 30)
    except (OSError, subprocess.SubprocessError):
        pass
    raw["selftest"] = sh("%ssmartctl -l selftest %s" % (SUDO, disk)) if disk else ""
    return raw


# ----------------------------------------------------------------------------
# Parsers (pure functions: text in, numbers out - easy to unit test)
# ----------------------------------------------------------------------------
def cpu_eos(model):
    """Intel ended servicing updates for these 7th gen Y/m chips on 31 Dec 2024 (intel.com spec pages)."""
    return bool(re.search(r"i5-7Y54|i7-7Y75|m3-7Y32", model or ""))


def ramtest_mb(meminfo):
    """Up to 1024 MB, always leaving 1.5 GB free so the live session survives; at least 128 MB."""
    m = re.search(r"MemAvailable:\s+(\d+)", meminfo or "")
    if not m:
        return 128
    avail = int(m.group(1)) // 1024
    return 0 if avail < 384 else max(128, min(1024, avail - 1536))   # 0 = too little free RAM, skip


def buyer_notes(p, raw=None):
    """Things a buyer should know that are not faults."""
    notes, model = [], p["cpu"].get("model") or ""
    if any("LPDDR" in str(r.get("type", "")) + str(r.get("speed", "")) for r in p.get("ram") or []) \
            or any("LPDDR" in str(v) for r in p.get("ram") or [] for v in r.values()) \
            or "Row Of Chips" in (raw or {}).get("dmi_memory", ""):
        notes.append(("ram", "ریم بورڈ پر ٹانکی ہوئی ہے، بڑھائی نہیں جا سکتی"))
    m = re.search(r"i[3579]-(\d)\d{3}(?!\d)|i[3579]-7Y\d\d", model)
    if m and (m.group(1) is None or int(m.group(1)) < 8):
        notes.append(("cpu", "اس پروسیسر پر ونڈوز 11 باضابطہ طور پر نہیں چلتی"))
    if cpu_eos(model):
        notes.append(("cpu", "اس پروسیسر کی سیکیورٹی اپڈیٹس Intel نے 31 Dec 2024 کو ختم کر دیں"))
    born = p.get("bios_date")
    if born and today().year - born.year >= 4:
        notes.append(("board", "بایوس %d سال پرانا ہے، بنانے والے کی سائٹ پر نیا ورژن دیکھیں" % (today().year - born.year)))
    return notes


def kv(text):
    """'Key: Value' lines -> dict (first occurrence wins)."""
    out = {}
    for line in (text or "").splitlines():
        if ":" in line and not line.strip().endswith(":"):
            k, v = line.split(":", 1)
            out.setdefault(k.strip(), v.strip())
    return out


def to_int(s):
    """'1,234' / '12 [3 TB]' -> 1234 / 12. None if no digits."""
    if s is None:
        return None
    m = re.search(r"\d[\d,]*", str(s))
    return int(m.group(0).replace(",", "")) if m else None


def parse_ram(text):
    sticks = []
    for blk in re.split(r"\n\s*\n", text or ""):
        if "Memory Device" not in blk:
            continue
        d = kv(blk)
        m = re.match(r"(\d+)\s*(MB|GB)", d.get("Size", ""))
        if not m:
            continue
        mb = int(m.group(1)) * (1024 if m.group(2) == "GB" else 1)
        sticks.append({
            "size_mb": mb, "type": d.get("Type", ""), "speed": d.get("Speed", ""),
            "manufacturer": d.get("Manufacturer", ""), "serial": d.get("Serial Number", ""),
            "part": d.get("Part Number", "").strip(), "locator": d.get("Locator", ""),
        })
    return sticks


def parse_cpu(lscpu, cpuinfo_model):
    d = kv(lscpu)
    sockets = to_int(d.get("Socket(s)")) or 1
    cores = (to_int(d.get("Core(s) per socket")) or 0) * sockets
    threads = to_int(d.get("CPU(s)")) or 0
    max_mhz = None
    m = re.search(r"[\d.]+", d.get("CPU max MHz", ""))
    if m:
        max_mhz = float(m.group(0))
    info_name = cpuinfo_model.split(":", 1)[1].strip() if ":" in (cpuinfo_model or "") else ""
    return {
        "model": d.get("Model name", ""), "cpuinfo_model": info_name, "cores": cores,
        "threads": threads, "max_mhz": max_mhz, "l3": d.get("L3 cache", ""),
        "l2": d.get("L2 cache", ""), "hypervisor": d.get("Hypervisor vendor", ""),
    }


def parse_smart(smart, nvme_log=""):
    """Works for NVMe and SATA smartctl output. Missing values stay None."""
    s = {"model": None, "serial": None, "hours": None, "cycles": None, "pct_used": None,
         "tb_written": None, "unsafe": None, "media_errors": None, "realloc": None,
         "pending": None, "is_nvme": "NVMe" in (smart or "") or bool(nvme_log),
         "health": None, "crit_warn": None, "spare": None, "spare_thr": None}
    d = kv(smart)
    m = re.search(r"overall-health self-assessment test result:\s*(\w+)", smart or "")
    s["health"] = m.group(1) if m else None
    cw = d.get("Critical Warning", "")
    s["crit_warn"] = int(cw, 16) if re.fullmatch(r"0x[0-9a-fA-F]+", cw) else None
    s["spare"] = to_int(d.get("Available Spare"))
    s["spare_thr"] = to_int(d.get("Available Spare Threshold"))
    s["model"] = d.get("Model Number") or d.get("Device Model")
    s["serial"] = d.get("Serial Number")
    s["hours"] = to_int(d.get("Power On Hours"))
    s["cycles"] = to_int(d.get("Power Cycles"))
    s["pct_used"] = to_int(d.get("Percentage Used"))
    s["unsafe"] = to_int(d.get("Unsafe Shutdowns"))
    s["media_errors"] = to_int(d.get("Media and Data Integrity Errors"))
    m = re.search(r"Data Units Written:\s*([\d,]+)\s*(?:\[([\d.,]+)\s*(TB|GB|PB)\])?", smart or "")
    if m:
        if m.group(2):
            val = float(m.group(2).replace(",", ""))
            s["tb_written"] = val * {"TB": 1, "GB": 0.001, "PB": 1000}[m.group(3)]
        else:
            s["tb_written"] = int(m.group(1).replace(",", "")) * 512000 / 1e12
    # SATA attribute table: ID NAME FLAG VALUE WORST THRESH TYPE UPDATED FAILED RAW
    for line in (smart or "").splitlines():
        cols = line.split()
        if len(cols) >= 10 and cols[0].isdigit():
            name, raw_v = cols[1], to_int(cols[9])
            if name == "Power_On_Hours" and s["hours"] is None:
                s["hours"] = raw_v
            elif name == "Power_Cycle_Count" and s["cycles"] is None:
                s["cycles"] = raw_v
            elif name == "Reallocated_Sector_Ct":
                s["realloc"] = raw_v
            elif name == "Current_Pending_Sector":
                s["pending"] = raw_v
            elif name in ("Unexpect_Power_Loss_Ct", "Power-Off_Retract_Count") and s["unsafe"] is None:
                s["unsafe"] = raw_v
            elif name == "Total_LBAs_Written" and raw_v is not None:
                s["tb_written"] = raw_v * 512 / 1e12
            elif name in ("Wear_Leveling_Count", "Media_Wearout_Indicator") and s["pct_used"] is None:
                s["pct_used"] = max(0, 100 - (to_int(cols[3]) or 100))
    # fallback: nvme-cli "smart-log"
    nk = {k.strip().lower().replace(" ", "_"): v for k, v in kv(nvme_log).items()}
    if s["hours"] is None:
        s["hours"] = to_int(nk.get("power_on_hours"))
    if s["cycles"] is None:
        s["cycles"] = to_int(nk.get("power_cycles"))
    if s["unsafe"] is None:
        s["unsafe"] = to_int(nk.get("unsafe_shutdowns"))
    if s["pct_used"] is None:
        s["pct_used"] = to_int(nk.get("percentage_used"))
    if s["media_errors"] is None:
        s["media_errors"] = to_int(nk.get("media_errors"))
    return s


def uevent_dict(text):
    out = {}
    for line in (text or "").splitlines():
        if line.startswith("POWER_SUPPLY_") and "=" in line:
            k, v = line.split("=", 1)
            out[k[len("POWER_SUPPLY_"):]] = v.strip()
    return out


def parse_battery(upower, uevent):
    """Merge upower + sysfs. Returns {'present': False} when there is no battery."""
    ue = uevent_dict(uevent)
    blk = re.search(r"(Device:[^\n]*battery[^\n]*\n(?:[ \t]+[^\n]*\n?)+)", upower or "")
    up = kv(blk.group(1)) if blk else {}
    if not ue and not up:
        return {"present": False}

    def num(s):
        m = re.search(r"-?[\d.]+", s or "")
        return float(m.group(0)) if m else None

    design = num(up.get("energy-full-design"))
    full = num(up.get("energy-full"))
    if design is None and ue:
        vmin = num(ue.get("VOLTAGE_MIN_DESIGN"))
        for dk, fk in (("ENERGY_FULL_DESIGN", "ENERGY_FULL"), ("CHARGE_FULL_DESIGN", "CHARGE_FULL")):
            if ue.get(dk) and ue.get(fk):
                mult = 1.0 if dk.startswith("ENERGY") else (vmin or 0) / 1e6
                design = num(ue[dk]) / 1e6 * (mult if mult else 1)
                full = num(ue[fk]) / 1e6 * (mult if mult else 1)
                break
    health = round(full / design * 100, 1) if design and full else num(up.get("capacity"))
    cycles = to_int(up.get("charge-cycles")) if up.get("charge-cycles", "N/A") not in ("N/A", "") else None
    if cycles is None:
        cycles = to_int(ue.get("CYCLE_COUNT"))
    if cycles is not None and cycles < 0:
        cycles = None
    date = None
    if ue.get("MANUFACTURE_YEAR"):
        date = "%s-%02d-%02d" % (ue["MANUFACTURE_YEAR"], to_int(ue.get("MANUFACTURE_MONTH")) or 1,
                                 to_int(ue.get("MANUFACTURE_DAY")) or 1)
    status = (up.get("state") or ue.get("STATUS") or "").strip()
    pw = num(up.get("energy-rate"))
    if pw is None and ue.get("POWER_NOW"):
        pw = (num(ue["POWER_NOW"]) or 0) / 1e6
    return {
        "status": status, "power_w": pw,
        "present": True, "design_wh": design, "full_wh": full, "health": health,
        "cycles": cycles, "serial": up.get("serial") or ue.get("SERIAL_NUMBER", ""),
        "model": up.get("model") or ue.get("MODEL_NAME", ""),
        "vendor": up.get("vendor") or ue.get("MANUFACTURER", ""), "date": date,
    }


def parse_ac(ac_uevent, upower=""):
    ue = uevent_dict(ac_uevent)
    lp = re.search(r"Device:[^\n]*line_power[^\n]*\n(?:[ \t]+[^\n]*\n?)+", upower or "")
    up_online = None
    if lp:
        up_online = kv(lp.group(0)).get("online", "").lower() == "yes"

    def f(k):
        try:
            return float(ue.get(k, ""))
        except ValueError:
            return None
    v, c = f("VOLTAGE_MAX"), f("CURRENT_MAX")
    watts = round(v * c / 1e12, 1) if v and c else None
    online = ue.get("ONLINE") == "1" if ue else bool(up_online)
    return {"online": online, "watts": watts, "known": bool(ue) or lp is not None}


def parse_edid(hexstr):
    try:
        b = bytes.fromhex(hexstr)
    except (ValueError, TypeError):
        return None
    if len(b) < 128 or b[:8] != bytes.fromhex("00ffffffffffff00"):
        return None
    mid = (b[8] << 8) | b[9]
    vendor = "".join(chr(((mid >> s) & 0x1F) + 64) for s in (10, 5, 0))
    name = None
    for i in (54, 72, 90, 108):
        d = b[i:i + 18]
        if d[:3] == b"\x00\x00\x00" and d[3] == 0xFC:
            name = d[5:18].decode("ascii", "ignore").split("\n")[0].strip()
    res = None
    d = b[54:72]
    if d[0] or d[1]:                       # first detailed timing descriptor = native mode
        res = (d[2] | ((d[4] & 0xF0) << 4), d[5] | ((d[7] & 0xF0) << 4))
    return {"vendor": vendor, "week": b[16], "year": b[17] + 1990, "name": name,
            "checksum_ok": sum(b[:128]) % 256 == 0, "res": res}


def parse_temps(text):
    """All 'label: +NN.N°C' readings (first number per line = current value)."""
    temps = []
    for line in (text or "").splitlines():
        m = re.match(r"^\s*([^:\n]+):\s+\+?(-?\d+(?:\.\d+)?)\s*°?C", line)
        if m:
            temps.append(float(m.group(2)))
    return temps


def parse_fans(text):
    return [int(x) for x in re.findall(r":\s+(\d+)\s*RPM", text or "")]


def parse_bios_date(text):
    m = re.search(r"Release Date:\s*(\d{2})/(\d{2})/(\d{4})", text or "")
    if m:
        try:
            return datetime.date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
        except ValueError:
            return None
    return None


def parse_chassis(text):
    return kv(text).get("Type", "")


def detect_mode(raw, manual=None):
    """'laptop' or 'desktop': forced by manual['mode'], else DMI chassis type, else battery present."""
    forced = (manual or {}).get("mode")
    if forced in ("laptop", "desktop"):
        return forced
    t = parse_chassis(raw.get("dmi_chassis", "")).lower()
    if any(k in t for k in LAPTOP_TYPES):
        return "laptop"
    if any(k in t for k in DESKTOP_TYPES):
        return "desktop"
    bat = parse_battery(raw.get("upower", ""), raw.get("battery_uevent", ""))
    return "laptop" if bat["present"] else "desktop"


def parse_all(raw):
    """Raw command text -> structured dict used by the rules."""
    p = {
        "system": kv(raw.get("dmi_system", "")),
        "bios": kv(raw.get("dmi_bios", "")),
        "board": kv(raw.get("dmi_board", "")),
        "bios_date": parse_bios_date(raw.get("dmi_bios", "")),
        "cpu": parse_cpu(raw.get("lscpu", ""), raw.get("cpuinfo_model", "")),
        "ram": parse_ram(raw.get("dmi_memory", "")),
        "mem_total_mb": (raw.get("meminfo_kb") or 0) / 1024.0,
        "ssd": parse_smart(raw.get("smart", ""), raw.get("nvme_smart", "")),
        "battery": parse_battery(raw.get("upower", ""), raw.get("battery_uevent", "")),
        "ac": parse_ac(raw.get("ac_uevent", ""), raw.get("upower", "")),
        "edid": None,
        "temps_before": parse_temps(raw.get("sensors_before", "")),
        "temps_after": parse_temps(raw.get("sensors_after", "")),
        "fans_after": parse_fans(raw.get("sensors_after", "")),
        "fans_before": parse_fans(raw.get("sensors_before", "")),
    }
    edids = raw.get("edid_hex") or {}
    keys = sorted(edids, key=lambda k: (0 if ("eDP" in k or "LVDS" in k) else 1, k))
    for k in keys:
        e = parse_edid(edids[k])
        if e:
            e["connector"] = k
            p["edid"] = e
            break
    return p


# ----------------------------------------------------------------------------
# Rules. Each returns one finding dict. Urdu text is what the user reads.
# ----------------------------------------------------------------------------
def finding(key, name, status, detail, short=""):
    return {"key": key, "purza": name, "status": status, "detail": detail,
            "short": short or key, "weight": WEIGHTS.get(key, 3)}


def claimed_new(manual):
    return str(manual.get("claimed_condition", "")).strip().lower() in ("new", "naya", "نیا")


def check_serial(p, manual, mode="laptop", raw_chassis=""):
    name = "سیریل نمبر کراس چیک"
    s, b = p["system"], p["board"]
    sys_s, board_s = s.get("Serial Number", ""), b.get("Serial Number", "")
    bad_fields = []
    if is_placeholder(sys_s):
        bad_fields.append("سسٹم سیریل")
    if is_placeholder(board_s):
        bad_fields.append("بورڈ سیریل")
    if is_placeholder(s.get("Manufacturer", "")):
        bad_fields.append("بنانے والی کمپنی کا نام")
    uuid = s.get("UUID", "").replace("-", "").lower()
    if uuid and re.fullmatch(r"0+|f+", uuid):
        bad_fields.append("UUID")
    ch_serial = kv(raw_chassis).get("Serial Number", "") if raw_chassis else ""
    chassis_note = None
    if (mode == "laptop" and ch_serial and sys_s and not is_placeholder(ch_serial) and not is_placeholder(sys_s)
            and norm_serial(ch_serial) != norm_serial(sys_s)):
        chassis_note = "چیسس سیریل (%s) سسٹم سیریل (%s) سے مختلف ہے" % (ch_serial, sys_s)
    info = "سسٹم: %s | بورڈ: %s | مینوفیکچرر: %s | ماڈل: %s" % (
        sys_s or "—", board_s or "—", s.get("Manufacturer", "—"), s.get("Product Name", "—"))
    if not (sys_s or board_s):
        return finding("serial", name, NA, "DMI میں سیریل نمبر نہیں ملے (VM یا ڈیٹا نہیں پڑھا گیا)")
    if mode == "desktop" and bad_fields:
        return finding("serial", name, WARN,
                       "خالی/ڈیفالٹ ویلیو: %s۔ اسمبلڈ (پرزے جوڑ کر بنائے) پی سی میں یہ عام ہے، برانڈڈ پی سی میں نہیں۔ %s"
                       % ("، ".join(bad_fields), info), "Serial placeholders (assembled PC?)")
    if len(bad_fields) >= 2:
        return finding("serial", name, BAD,
                       "فیکٹری کے خالی/ڈیفالٹ ویلیو ملے: %s۔ بورڈ بدلا ہوا یا غیر پروگرام شدہ ہو سکتا ہے۔ %s"
                       % ("، ".join(bad_fields), info), "Serial placeholders: " + ",".join(bad_fields))
    if bad_fields:
        return finding("serial", name, WARN, "خالی/ڈیفالٹ ویلیو ملی: %s۔ %s" % ("، ".join(bad_fields), info),
                       "Serial placeholder: " + ",".join(bad_fields))
    if chassis_note:
        return finding("serial", name, WARN, chassis_note + "۔ بورڈ یا باڈی بدلی ہو سکتی ہے۔ " + info, "Chassis serial differs")
    return finding("serial", name, OK, "سیریل نمبر درست پروگرام شدہ ہیں۔ " + info, "Serials programmed")


def check_cpu(p, manual):
    name = "سی پی یو (CPU)"
    c = p["cpu"]
    if not c["model"]:
        return finding("cpu", name, NA, "CPU کی معلومات نہیں ملیں")
    probs = []
    norm = lambda x: re.sub(r"\s+", " ", x or "").strip().lower()
    if c["cpuinfo_model"] and norm(c["cpuinfo_model"]) != norm(c["model"]):
        probs.append("lscpu اور /proc/cpuinfo کے نام مختلف ہیں")
    if c["threads"] and c["cores"] and c["threads"] < c["cores"]:
        probs.append("تھریڈز کورز سے کم ہیں (ناممکن)")
    if re.search(r"i[79]-|ryzen [79]|core\(tm\) [79]", c["model"].lower()) and 0 < c["cores"] < 4:
        probs.append("i7/i9/Ryzen7+ نام مگر کورز 4 سے کم")
    info = "%s | کورز: %s | تھریڈز: %s | زیادہ سے زیادہ: %s MHz | L3: %s" % (
        c["model"], c["cores"], c["threads"], c["max_mhz"] or "—", c["l3"] or "—")
    if c["hypervisor"]:
        return finding("cpu", name, NA, "یہ ورچوئل مشین ہے (%s)، اصل ہارڈویئر نہیں" % c["hypervisor"])
    if probs:
        return finding("cpu", name, WARN, "؛ ".join(probs) + "۔ " + info, "CPU mismatch")
    return finding("cpu", name, OK, info, "CPU " + c["model"])


def check_ram(p, manual):
    name = "ریم (RAM)"
    sticks = p["ram"]
    if not sticks:
        return finding("ram", name, NA, "RAM اسٹکس کی تفصیل نہیں ملی")
    total = sum(s["size_mb"] for s in sticks)
    probs = []
    for field, label in (("speed", "اسپیڈ"), ("manufacturer", "کمپنی"), ("part", "پارٹ نمبر")):
        if len({s[field] for s in sticks}) > 1:
            probs.append("اسٹکس کی %s مختلف ہے" % label)
    if any(is_placeholder(s["manufacturer"]) or is_placeholder(s["part"]) for s in sticks):
        probs.append("کسی اسٹک پر کمپنی/پارٹ نمبر خالی ہے")
    if p["mem_total_mb"] and p["mem_total_mb"] < 0.80 * total:
        probs.append("سسٹم کو %.1f GB ملی جبکہ اسٹکس %.1f GB بتاتی ہیں" % (p["mem_total_mb"] / 1024, total / 1024))
    info = " + ".join("%d GB %s %s (%s)" % (s["size_mb"] // 1024, s["type"], s["speed"], s["manufacturer"] or "؟")
                      for s in sticks)
    if len(sticks) == 1:
        info += " | صرف ایک اسٹک: سنگل چینل (رفتار کم، جعلسازی نہیں)"
    if probs:
        return finding("ram", name, WARN, "؛ ".join(probs) + "۔ " + info, "RAM issues: %d" % len(probs))
    return finding("ram", name, OK, "کل %d GB۔ %s" % (total // 1024, info), "RAM %d GB" % (total // 1024))


def check_ssd(p, manual, s=None, key="ssd", name="ایس ایس ڈی (SSD)"):
    s = s or p["ssd"]
    if s["hours"] is None and s["pct_used"] is None:
        return finding(key, name, NA, "SMART ڈیٹا نہیں ملا")
    bad, warn = [], []
    if s["health"] and s["health"].upper() != "PASSED":
        bad.append("SMART مجموعی صحت: %s (ناکام)" % s["health"])
    if s["crit_warn"]:
        bad.append("NVMe کریٹیکل وارننگ فعال (0x%02x)" % s["crit_warn"])
    if s["spare"] is not None and s["spare_thr"] is not None and s["spare"] <= s["spare_thr"]:
        bad.append("ریزرو بلاکس ختم ہونے کو (Spare %d%%، حد %d%%)" % (s["spare"], s["spare_thr"]))
    elif s["spare"] is not None and s["spare"] < 50:
        warn.append("ریزرو بلاکس کم (%d%%)" % s["spare"])
    if s["pct_used"] is not None and s["pct_used"] >= 80:
        bad.append("ڈرائیو %d%% استعمال ہو چکی" % s["pct_used"])
    elif s["pct_used"] is not None and s["pct_used"] >= 50:
        warn.append("ڈرائیو %d%% استعمال ہو چکی" % s["pct_used"])
    if s["media_errors"]:
        bad.append("میڈیا ایررز: %d" % s["media_errors"])
    if s["realloc"]:
        (bad if s["realloc"] >= 50 else warn).append("ری الوکیٹڈ سیکٹرز: %d" % s["realloc"])
    if s["pending"]:
        warn.append("پینڈنگ سیکٹرز: %d" % s["pending"])
    if claimed_new(manual):
        if s["hours"] is not None and s["hours"] > 50:
            bad.append("نیا کہا گیا مگر پاور آن آورز %d ہیں (نئے میں 50 سے کم)" % s["hours"])
        if s["cycles"] is not None and s["cycles"] > 100:
            bad.append("نیا کہا گیا مگر پاور سائیکلز %d ہیں (نئے میں 100 سے کم)" % s["cycles"])
    elif s["hours"] is not None and s["hours"] >= 20000:
        warn.append("بہت زیادہ استعمال: %d گھنٹے" % s["hours"])
    info = "ماڈل: %s | آورز: %s | سائیکلز: %s | استعمال: %s%% | لکھا گیا: %s TB" % (
        s["model"] or "—", s["hours"], s["cycles"], s["pct_used"],
        "%.1f" % s["tb_written"] if s["tb_written"] is not None else "—")
    short = "SSD %sh, %s cycles, %s%% used" % (s["hours"], s["cycles"], s["pct_used"])
    if bad:
        return finding(key, name, BAD, "؛ ".join(bad + warn) + "۔ " + info, short)
    if warn:
        return finding(key, name, WARN, "؛ ".join(warn) + "۔ " + info, short)
    return finding(key, name, OK, info, short)


def check_unsafe(p, manual):
    name = "اچانک بند ہونا (Unsafe Shutdowns)"
    n = p["ssd"]["unsafe"]
    if n is None:
        return finding("unsafe", name, NA, "یہ ڈیٹا اس SSD سے نہیں ملا")
    info = "ان سیف شٹ ڈاؤن: %d (پاور آن آورز: %s)" % (n, p["ssd"]["hours"])
    if n > 500:
        return finding("unsafe", name, BAD, info + "۔ لیپ ٹاپ بار بار زبردستی بند ہوتا رہا", "Unsafe shutdowns %d" % n)
    if n > 150 or (claimed_new(manual) and n > 10):
        return finding("unsafe", name, WARN, info + "۔ معمول سے زیادہ؛ بار بار کریش یا بیٹری ختم ہوتی رہی ہو سکتی ہے",
                       "Unsafe shutdowns %d" % n)
    return finding("unsafe", name, OK, info, "Unsafe shutdowns %d" % n)


def check_battery(p, manual):
    name = "بیٹری"
    b = p["battery"]
    if not b["present"]:
        return finding("battery", name, NA, "بیٹری نہیں ملی (No Battery / Desktop)", "No battery")
    h, cyc = b["health"], b["cycles"]
    if h is None:
        return finding("battery", name, NA, "بیٹری ملی مگر صحت کا ڈیٹا نہیں نکلا")
    info = "ڈیزائن: %s Wh | موجودہ فل چارج: %s Wh | صحت: %s%% | سائیکلز: %s" % (
        round(b["design_wh"], 2) if b["design_wh"] else "—",
        round(b["full_wh"], 2) if b["full_wh"] else "—", h, cyc if cyc is not None else "—")
    short = "Battery %s%% health, %s cycles" % (h, cyc)
    bad, warn = [], []
    if h < 70 or (h < 80 and cyc is not None and cyc >= 300):
        bad.append("بیٹری کی صحت %s%% ہے، بیٹری تقریباً ختم" % h)
    elif h < 80:
        warn.append("بیٹری کی صحت 80%% سے کم (%s%%)" % h)
    if cyc is not None and cyc >= 500:
        warn.append("سائیکلز بہت زیادہ (%d)" % cyc)
    if h > 110:
        warn.append("صحت 110%% سے اوپر آ رہی ہے، ریڈنگ مشکوک ہے")
    if claimed_new(manual) and cyc is not None and cyc > 50:
        bad.append("نیا کہا گیا مگر بیٹری سائیکلز %d ہیں" % cyc)
    if bad:
        return finding("battery", name, BAD, "؛ ".join(bad + warn) + "۔ " + info, short)
    if warn:
        return finding("battery", name, WARN, "؛ ".join(warn) + "۔ " + info, short)
    return finding("battery", name, OK, info, short)


def check_board(p, manual, mode="laptop"):
    name = "مدر بورڈ / بایوس"
    b, bios, d = p["board"], p["bios"], p["bios_date"]
    if not b and not bios:
        return finding("board", name, NA, "بورڈ/بایوس کی معلومات نہیں ملیں")
    probs, severe = [], False
    if is_placeholder(b.get("Manufacturer", "")):
        probs.append("بورڈ بنانے والی کمپنی 'To be filled' / خالی ہے")
        if is_placeholder(p["system"].get("Serial Number", "")) and mode == "laptop":
            severe = True
    if is_placeholder(bios.get("Version", "")):
        probs.append("بایوس ورژن خالی ہے")
    if d and d > today():
        probs.append("بایوس کی تاریخ مستقبل کی ہے")
        severe = True
    info = "بایوس: %s %s (%s) | بورڈ: %s %s" % (bios.get("Vendor", "—"), bios.get("Version", "—"),
                                                d.isoformat() if d else "—", b.get("Manufacturer", "—"),
                                                b.get("Product Name", "—"))
    if severe:
        return finding("board", name, BAD, "؛ ".join(probs) + "۔ بورڈ بدلا ہوا/نان برانڈڈ ہو سکتا ہے۔ " + info,
                       "Board/BIOS tampering signs")
    if probs:
        return finding("board", name, WARN, "؛ ".join(probs) + "۔ " + info, "Board/BIOS placeholder")
    return finding("board", name, OK, info, "BIOS " + (d.isoformat() if d else "?"))


def check_display(p, manual):
    name = "ڈسپلے (LCD / EDID)"
    e = p["edid"]
    if not e:
        return finding("display", name, NA, "EDID نہیں ملا")
    probs = []
    if e["vendor"] not in PANEL_VENDORS:
        probs.append("پینل بنانے والی کمپنی '%s' غیر معروف ہے" % e["vendor"])
    bd = p["bios_date"]
    if bd and e["year"] > bd.year + 1:
        probs.append("پینل %d کا ہے جبکہ بایوس %d کا، اسکرین بعد میں بدلی گئی ہو سکتی ہے" % (e["year"], bd.year))
    if e["year"] > today().year:
        probs.append("پینل کا سال مستقبل کا ہے")
    if not e.get("checksum_ok", True):
        probs.append("EDID کا چیک سم غلط ہے (ڈیٹا خراب یا چھیڑ چھاڑ شدہ)")
    info = "پینل: %s %s | سال: %d ہفتہ %d | اصل ریزولوشن: %s" % (
        e["vendor"], e["name"] or "", e["year"], e["week"], "%dx%d" % e["res"] if e.get("res") else "—")
    if probs:
        return finding("display", name, WARN, "؛ ".join(probs) + "۔ " + info, "LCD maybe replaced")
    return finding("display", name, OK, info, "LCD %s %d" % (e["vendor"], e["year"]))


def gpu_vendor(text):
    t = (text or "").lower()
    for key, v in (("nvidia", "nvidia"), ("geforce", "nvidia"), ("intel", "intel"), ("amd", "amd"),
                   ("ati ", "amd"), ("radeon", "amd")):
        if key in t:
            return v
    return None


def check_gpu(p, manual, raw):
    name = "جی پی یو (GPU)"
    pci = [l for l in raw.get("lspci_vga", "").splitlines() if l.strip()]
    if not pci:
        return finding("gpu", name, NA, "lspci میں GPU نہیں ملا")
    renderer = ""
    for line in raw.get("glxinfo", "").splitlines():
        if "renderer" in line.lower():
            renderer = line.split(":", 1)[-1].strip()
    pci_vendors = {gpu_vendor(l) for l in pci} - {None}
    info = "lspci: %s | glxinfo: %s" % (" / ".join(l.split(": ", 1)[-1][:70] for l in pci), renderer or "—")
    if not renderer or "llvmpipe" in renderer.lower() or "software" in renderer.lower():
        return finding("gpu", name, NA, "glxinfo سے رینڈرر نہیں ملا (ڈرائیور لوڈ نہیں)۔ " + info)
    rv = gpu_vendor(renderer)
    if rv and pci_vendors and rv not in pci_vendors:
        return finding("gpu", name, WARN, "lspci اور glxinfo کی GPU کمپنی مختلف ہے۔ " + info, "GPU mismatch")
    return finding("gpu", name, OK, info, "GPU " + (renderer or "")[:40])


def check_ports(p, manual, raw):
    info_note = False
    name = "پورٹس اور وائی فائی"
    all_pci = raw.get("lspci_all", "")
    if not all_pci and not raw.get("lsusb_t"):
        return finding("ports", name, NA, "USB/PCI کا ڈیٹا نہیں ملا")
    speeds = [int(x) for x in re.findall(r"Driver=xhci[^,]*,\s*(\d+)M", raw.get("lsusb_t", ""))]
    wifi = [l.split(": ", 1)[-1] for l in all_pci.splitlines() if re.search(r"Network controller|Wireless", l)]
    mbps = raw.get("wifi_mbps")
    probs = []
    if speeds and max(speeds) < 5000:
        probs.append("کوئی USB 3.x کنٹرولر نہیں ملا (صرف USB 2.0)")
    if not wifi:
        probs.append("وائی فائی کارڈ نہیں ملا")
    if re.search(r"Hard blocked: yes", raw.get("rfkill", "")):
        info_note = True    # a switch or airplane mode, not a fault
    bt = bool(re.search(r"bluetooth", raw.get("lsusb", "") + raw.get("rfkill", ""), re.I))
    info = "بلوٹوتھ: %s | USB اسپیڈز: %s | وائی فائی: %s | اسپیڈ ٹیسٹ: %s" % ("ہے" if bt else "نہیں ملا",
        ", ".join("%dM" % s for s in speeds) or "—", re.sub(r"\s*\[[0-9a-f]{4}:[0-9a-f]{4}\].*", "", wifi[0]) if wifi else "—",
        ("%s Mbps" % mbps) if mbps else "انٹرنیٹ نہیں تھا / ناپا نہیں")
    if probs:
        return finding("ports", name, WARN, "؛ ".join(probs) + "۔ " + info, "Ports/WiFi issue")
    if info_note:
        info += " | وائی فائی/بلوٹوتھ سوئچ سے بند ہیں (چلا کر دیکھیں)"
    return finding("ports", name, OK, info, "WiFi " + (wifi[0][:30] if wifi else "?"))


def check_thermal(p, manual, raw):
    name = "حرارت / پنکھا (Stress Test)"
    after, before = p["temps_after"], p["temps_before"]
    if not after:
        return finding("thermal", name, NA, "سٹریس ٹیسٹ کے بعد درجہ حرارت نہیں ملا")
    mx = max(after)
    cpu = p["cpu"]
    probs, status = [], OK
    if mx >= 90:
        status = BAD
        probs.append("لوڈ پر %.0f°C تک گیا (90 سے اوپر): تھرمل پیسٹ/پنکھا مسئلہ" % mx)
    elif mx >= 80:
        status = WARN
        probs.append("لوڈ پر %.0f°C (80 سے اوپر)" % mx)
    if p["fans_after"] and all(f == 0 for f in p["fans_after"]) and not fanless(cpu.get("model"), mx):
        status = BAD if status == BAD else WARN
        probs.append("لوڈ کے دوران پنکھا 0 RPM")
    if raw.get("mhz_after") and cpu.get("max_mhz") and raw["mhz_after"] < 0.55 * cpu["max_mhz"]:
        status = BAD if status == BAD else WARN
        probs.append("لوڈ پر CPU اسپیڈ گر گئی (%d MHz) - تھروٹلنگ" % raw["mhz_after"])
    rpm = max(p["fans_after"]) if p["fans_after"] else 0
    fan = "%d RPM" % rpm if rpm else ("Fanless / No RPM sensor" if fanless(cpu.get("model"), mx) else "0 RPM")
    info = "پہلے: %s°C | بعد: %s°C | پنکھا: %s | ٹیسٹ: %s سیکنڈ" % (
        max(before) if before else "—", mx, fan,
        raw.get("stress_secs", "—"))
    return finding("thermal", name, status, ("؛ ".join(probs) + "۔ " if probs else "") + info,
                   "Max temp %.0fC under load" % mx)


def check_osdate(p, manual, raw):
    name = "او ایس انسٹال کی تاریخ"
    ep, hours = raw.get("os_install_epoch"), p["ssd"]["hours"]
    if not ep:
        return finding("osdate", name, NA, "ونڈوز پارٹیشن/تاریخ نہیں ملی")
    d = datetime.date.fromtimestamp(ep)
    age_days = (today() - d).days
    info = "ونڈوز انسٹال: %s (%d دن پہلے) | SSD آورز: %s" % (d.isoformat(), age_days, hours)
    if hours and hours > 500 and age_days * 24 < hours * 0.25:
        return finding("osdate", name, WARN,
                       "ونڈوز حال ہی میں دوبارہ ڈالی گئی جبکہ SSD بہت چلا ہوا ہے۔ پرانی چیز نئی بنا کر بیچنے کا شک۔ " + info,
                       "OS reinstalled recently on old SSD")
    return finding("osdate", name, OK, info, "OS installed " + d.isoformat())


def check_charger(p, manual):
    name = "چارجر"
    ac = p["ac"]
    bat = p["battery"]
    bstat = (bat.get("status") or "").lower() if bat.get("present") else ""
    if ac["online"] and bstat == "discharging":
        return finding("charger", name, BAD,
                       "چارجر لگا ہوا ہے مگر بیٹری ڈسچارج ہو رہی ہے: چارجر کمزور/خراب ہے یا پورٹ کا مسئلہ",
                       "Plugged in but battery discharging")
    got = manual.get("charger_watt")
    need = manual.get("required_watt")
    watts = got if got else ac["watts"]
    if watts and need:
        info = "چارجر: %s W | لیپ ٹاپ کو چاہیے: %s W" % (watts, need)
        if float(watts) < 0.9 * float(need):
            return finding("charger", name, BAD,
                           "چارجر کم واٹ کا ہے، شاید لوکل / غیر اصل۔ اس سے بیٹری خراب ہو سکتی ہے۔ " + info,
                           "Charger %sW < needed %sW" % (watts, need))
        if bstat == "charging" and bat.get("power_w"):
            info += " | چارجنگ ہو رہی ہے (%.1f W)" % bat["power_w"]
        return finding("charger", name, OK, info, "Charger %sW ok" % watts)
    if ac["known"] and not ac["online"]:
        return finding("charger", name, NA, "چارجر لگا ہوا نہیں تھا (چارجر لگا کر ٹیسٹ دوبارہ کریں)")
    if ac["online"] and bstat in ("charging", "full", "not charging"):
        extra = " (%.1f W)" % bat["power_w"] if bat.get("power_w") and bstat == "charging" else ""
        return finding("charger", name, OK,
                       "چارجر لگا ہے اور بیٹری %s%s۔ واٹ کا لیبل درج کریں تو مقابلہ بھی ہو جائے گا" % (bstat, extra),
                       "Charger works (%s)" % bstat)
    return finding("charger", name, NA, "چارجر کے واٹ/ضرورت کا ڈیٹا نہیں ملا۔ چارجر کے لیبل سے واٹ درج کریں")


def check_windows(p, manual, raw):
    name = "ونڈوز لائسنس"
    key = raw.get("msdm_key", "")
    if key:
        return finding("windows", name, OK,
                       "بایوس میں OEM کی موجود ہے (آخری حصہ: ...%s)۔ ونڈوز اصل لائسنس سے چل سکتی ہے" % key[-5:],
                       "Windows OEM key present")
    if raw.get("os_install_epoch"):
        return finding("windows", name, WARN,
                       "بایوس میں OEM کی نہیں ملی مگر ونڈوز انسٹال ہے۔ یہ ریٹیل/والیوم لائسنس بھی ہو سکتا ہے اور کریک بھی۔ "
                       "ونڈوز میں slmgr /xpr چلا کر دیکھیں۔ یہ صرف اندازہ ہے", "No OEM key, Windows installed")
    return finding("windows", name, NA, "بایوس میں کی نہیں اور ونڈوز بھی نہیں ملی (لینکس/خالی لیپ ٹاپ ہو سکتا ہے)")


def cpu_launch_year(model):
    """Year this CPU generation was launched (None if unknown)."""
    m = re.search(r"(\d+)(?:st|nd|rd|th) Gen", model or "")
    gen = int(m.group(1)) if m else None
    if gen is None:
        m = re.search(r"\bi[3579]-(\d{4,5})", model or "")
        if m:
            n = m.group(1)
            gen = int(n[:2]) if (len(n) == 5 or n[0] == "1") else int(n[0])
    if gen in INTEL_GEN_YEAR:
        return INTEL_GEN_YEAR[gen]
    m = re.search(r"Ryzen \d (\d)\d{3}", model or "")
    if m:
        return RYZEN_SERIES_YEAR.get(int(m.group(1)))
    return None


def check_mfgdate(p, manual):
    name = "تیاری کی تاریخ / اصل عمر"
    years = {}
    if p["bios_date"]:
        years["بایوس"] = p["bios_date"].year
    if p["edid"]:
        bios_year = p["bios_date"].year if p["bios_date"] else None
        if not (bios_year and bios_year - p["edid"]["year"] >= 4):    # panels often carry a dummy year
            years["اسکرین"] = p["edid"]["year"]
    if p["battery"].get("date"):
        years["بیٹری"] = int(p["battery"]["date"][:4])
    if not years:
        return finding("mfgdate", name, NA, "کسی پرزے کی تاریخ نہیں ملی")
    oldest = min(years.values())
    hours = p["ssd"]["hours"]
    days = round(hours / 24) if hours else None
    info = "تاریخیں: %s" % "، ".join("%s %d" % kv_ for kv_ in years.items())
    if days is not None:
        info += " | SSD چلنے کا وقت: %d دن مسلسل (روز 4-8 گھنٹے ہو تو %.1f سے %.1f سال)" % (
            days, hours / 8 / 365, hours / 4 / 365)
    floor_year = cpu_launch_year(p["cpu"]["model"]) or (p["bios_date"].year if p["bios_date"] else None)
    impossible = bool(hours and floor_year and hours > (today().year - floor_year + 1) * 8760)
    cy = manual.get("claimed_year")
    probs, hard = [], False
    if impossible:
        probs.append("SSD کے گھنٹے CPU/بایوس کی عمر سے زیادہ ہیں: ڈرائیو کسی اور مشین کی ہو سکتی ہے")
    floor = cpu_launch_year(p["cpu"]["model"])
    if floor:
        info += " | CPU %d میں لانچ ہوا" % floor
        if cy and int(cy) < floor:
            probs.append("دکاندار %s کا کہہ رہا ہے مگر یہ CPU %d میں آیا، ناممکن" % (cy, floor))
            hard = True
        if p["bios_date"] and p["bios_date"].year < floor:
            probs.append("بایوس (%d) CPU کے لانچ (%d) سے پہلے کا ہے، CPU یا بورڈ بدلا ہو سکتا ہے"
                         % (p["bios_date"].year, floor))
    if cy:
        for part, yr in years.items():
            if int(cy) - yr >= 2:
                probs.append("دکاندار %s کا کہہ رہا ہے مگر %s %d کا ہے" % (cy, part, yr))
    if not cy and today().year - oldest >= 6:     # age alone is information, not a mismatch
        info += " | " + ("سب سے پرانا پرزہ %d کا ہے (%d سال پرانا)" % (oldest, today().year - oldest))
    if probs:
        return finding("mfgdate", name, BAD if hard else WARN, "؛ ".join(probs) + "۔ " + info, "Age mismatch vs claim")
    return finding("mfgdate", name, OK, info, "Oldest part %d" % oldest)


def is_rotational(lsblk):
    """ROTA (last column) of the internal drive. NVMe wins; a USB stick must not decide this."""
    rows = [line.split() for line in (lsblk or "").splitlines() if line.split()]
    if any(r[0].startswith("nvme") for r in rows):
        return False
    disks = [r for r in rows if not r[0].startswith(("loop", "zram", "sr"))]
    return bool(disks) and all(r[-1] == "1" for r in disks)


def fanless(model, max_temp):
    """Intel Y-series laptops usually have no fan; only believe that while they stay cool."""
    return bool(re.search(r"i\d-\d{1,2}Y\d\d|m[357]-\d{1,2}Y\d\d", model or "")) and max_temp < 80


def check_diskspeed(p, raw):
    name = "SSD ریڈ اسپیڈ"
    v = raw.get("disk_read_mbps")
    if not v:
        return finding("diskspeed", name, NA, "اسپیڈ ٹیسٹ نہیں ہوا")
    if is_rotational(raw.get("lsblk", "")):
        return finding("diskspeed", name, NA, "یہ HDD ہے، %.0f MB/s" % v)
    nvme = p["ssd"]["is_nvme"]
    floor = 500 if nvme else 250
    info = "ریڈ اسپیڈ: %.0f MB/s (%s)" % (v, "NVMe" if nvme else "SATA")
    if v < floor:
        return finding("diskspeed", name, WARN, info + "۔ توقع سے کم، ڈرائیو سست یا نقلی ہو سکتی ہے",
                       "Disk slow %.0f MB/s" % v)
    return finding("diskspeed", name, OK, info, "Disk %.0f MB/s" % v)


def check_selftest(raw):
    name = "SMART شارٹ سیلف ٹیسٹ"
    text = raw.get("selftest", "") or ""
    line = next((l for l in text.splitlines() if re.match(r"\s*#?\s*1\b", l)), "")
    if not line:
        return finding("selftest", name, NA, "سیلف ٹیسٹ کا نتیجہ نہیں ملا (ڈرائیو سپورٹ نہیں کرتی یا ٹیسٹ جاری)")
    low = line.lower()
    if "without error" in low:
        return finding("selftest", name, OK, "ڈرائیو کا اپنا ٹیسٹ بغیر ایرر مکمل", "Self-test passed")
    if "progress" in low or "running" in low:
        return finding("selftest", name, NA, "ٹیسٹ ابھی جاری تھا")
    if any(k in low for k in ("fail", "error", "read", "unknown", "electrical", "servo")):
        return finding("selftest", name, BAD, "ڈرائیو کا اپنا ٹیسٹ ناکام: " + line.strip()[:80], "Self-test FAILED")
    return finding("selftest", name, WARN, "ٹیسٹ مکمل نہیں ہوا / ابہام: " + line.strip()[:80], "Self-test inconclusive")


def check_security(p, raw, mode):
    name = "سیکیورٹی (UEFI / Secure Boot / TPM)"
    if "efi" not in raw:
        return finding("security", name, NA, "ڈیٹا نہیں ملا")
    sb = (raw.get("secureboot") or "").strip() or "نامعلوم"
    info = "UEFI: %s | Secure Boot: %s | TPM: %s" % ("ہاں" if raw.get("efi") else "نہیں (Legacy)", sb,
                                                     "ہے" if raw.get("tpm") else "نہیں")
    yr = p["bios_date"].year if p["bios_date"] else None
    if mode == "laptop" and yr and yr >= 2021 and not raw.get("tpm"):
        return finding("security", name, WARN, "2021 کے بعد کے لیپ ٹاپ میں TPM ہونا چاہیے، یہاں نہیں ملا "
                       "(BIOS میں بند ہو سکتا ہے)۔ " + info, "No TPM on recent laptop")
    return finding("security", name, OK, info, "UEFI/TPM info")


def check_prevdata(raw, manual):
    name = "پرانا ڈیٹا / کریش ہسٹری"
    prof, dumps = raw.get("os_profiles"), raw.get("os_minidumps")
    if prof is None and dumps is None:
        return finding("prevdata", name, NA, "ونڈوز پارٹیشن نہیں ملی، پرانا ڈیٹا چیک نہیں ہو سکا")
    probs = []
    if prof and claimed_new(manual):
        probs.append("نیا کہا گیا مگر %d پرانے یوزر پروفائل موجود ہیں" % prof)
    if dumps and dumps >= 3:
        probs.append("%d کریش ڈمپ فائلیں (بلیو اسکرین کی تاریخ)، ہارڈویئر یا ڈرائیور کا مسئلہ" % dumps)
    info = "یوزر پروفائل: %s | کریش ڈمپ: %s" % (prof, dumps)
    if prof and not claimed_new(manual) and not probs:
        info += " | پچھلے مالک کا ڈیٹا موجود ہے (خریدنے کے بعد مکمل فارمیٹ کروائیں)"
    if probs:
        return finding("prevdata", name, WARN, "؛ ".join(probs) + "۔ " + info, "Old data / crash dumps")
    return finding("prevdata", name, OK, info, "Old data present" if prof or dumps else "No old data")


def check_ramtest(raw):
    name = "ریم ٹیسٹ (memtester)"
    out = raw.get("ramtest", "")
    if not out.strip():
        return finding("ramtest", name, NA, "memtester نہیں چلا")
    if "FAILURE" in out.upper():
        return finding("ramtest", name, BAD, "RAM ٹیسٹ میں ایرر ملا، RAM خراب ہے", "RAM test FAILED")
    if "Done" in out or "ok" in out:
        return finding("ramtest", name, OK, "%d MB کا 1 پاس مکمل، کوئی ایرر نہیں" % (raw.get("ramtest_mb") or 128), "RAM test pass")
    return finding("ramtest", name, NA, "ٹیسٹ کا نتیجہ واضح نہیں")


def norm_serial(s):
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def check_sticker(p, manual):
    name = "اسٹیکر سیریل بمقابلہ سافٹ ویئر سیریل"
    st = norm_serial(manual.get("sticker_serial"))
    sysn = norm_serial(p["system"].get("Serial Number", ""))
    if not st:
        return finding("sticker", name, NA, "اسٹیکر کا سیریل درج نہیں کیا گیا")
    if not sysn or is_placeholder(p["system"].get("Serial Number", "")):
        return finding("sticker", name, WARN, "اسٹیکر: %s مگر سافٹ ویئر میں سیریل خالی ہے" % st, "Sticker vs empty serial")
    ocr = manual.get("sticker_source") == "ocr"
    if st == sysn:
        read = manual.get("sticker_ocr_read")
        extra = " (تصویر سے خودکار پڑھا%s)" % ("؛ OCR نے لکھا: %s" % read if read and norm_serial(read) != sysn else "") if ocr else ""
        return finding("sticker", name, OK, "دونوں سیریل ایک جیسے ہیں: %s%s" % (st, extra), "Sticker serial matches")
    if ocr:      # OCR can misread: never a hard accusation, ask the buyer to look at the sticker
        return finding("sticker", name, WARN,
                       "تصویر سے خودکار پڑھا: %s | سافٹ ویئر: %s۔ نہیں ملے۔ OCR میں غلطی ہو سکتی ہے، اسٹیکر خود پڑھ کر دیکھیں" % (st, sysn),
                       "Sticker (OCR) differs - check by eye")
    return finding("sticker", name, BAD, "اسٹیکر: %s | سافٹ ویئر: %s۔ نہیں ملتے، بورڈ یا باڈی بدلی ہو سکتی ہے" % (st, sysn),
                   "Sticker serial MISMATCH")


def check_hw(hw, mode="laptop"):
    """Findings from the interactive tests (screen / keyboard / audio-video)."""
    out = []
    sc = hw.get("screen")
    if sc is None:
        out.append(finding("screen", "اسکرین ٹیسٹ (ڈیڈ پکسل)", NA, "ٹیسٹ نہیں چلا"))
    elif sc.get("defects"):
        out.append(finding("screen", "اسکرین ٹیسٹ (ڈیڈ پکسل)", BAD, "صارف نے ڈیڈ پکسل/لکیر/دھبہ دیکھا", "Screen defect seen"))
    else:
        out.append(finding("screen", "اسکرین ٹیسٹ (ڈیڈ پکسل)", OK, "5 رنگوں میں کوئی خرابی نہیں دیکھی گئی", "Screen clean"))
    kb = hw.get("keyboard")
    if kb is None:
        out.append(finding("keyboard", "کی بورڈ / ٹریک پیڈ", NA, "ٹیسٹ نہیں چلا"))
    else:
        miss = kb.get("missing_keys", [])
        probs = []
        if len(miss) > 0:
            probs.append("نہ دبنے والی کیز: %s" % " ".join(miss[:15]))
        if mode == "laptop" and not kb.get("scroll"):
            probs.append("2 انگلیوں کا اسکرول نہیں ملا")
        if mode == "laptop" and not kb.get("middle_click"):
            probs.append("3 انگلیوں کا ٹیپ نہیں ملا")
        st = OK if not probs else (BAD if len(miss) > 3 else WARN)
        out.append(finding("keyboard", "کی بورڈ / ٹریک پیڈ" if mode == "laptop" else "کی بورڈ", st,
                           "؛ ".join(probs) if probs else "تمام کیز اور ٹریک پیڈ ٹھیک چلے" if mode == "laptop" else "تمام کیز ٹھیک چلیں",
                           "Keyboard missing %d" % len(miss)))
    av = hw.get("av")
    if av is None:
        out.append(finding("avtest", "سپیکر / مائیک / کیمرا / فنگر پرنٹ", NA, "ٹیسٹ نہیں چلا"))
    else:
        probs = []
        if av.get("speaker") is False:
            probs.append("اسپیکر سے آواز نہیں/ایک طرف سے آئی")
        if av.get("mic") is False:
            probs.append("مائیک ریکارڈنگ ٹھیک نہیں")
        if av.get("webcam") is False and mode == "laptop":
            probs.append("ویب کیم خراب/نہیں ملا")
        fp = av.get("fingerprint", {})
        fpt = "فنگر پرنٹ: %s" % ("ملا (%s)" % fp.get("model", "") if fp.get("found") else "USB پر نہیں ملا (اندرونی SPI سینسر ہو تو نظر نہیں آتا)")
        auto = ""
        if av.get("auto"):
            au, cam = av.get("audio") or {}, av.get("camera") or {}
            auto = " | خودکار ٹیسٹ: آواز (%s) - %s؛ کیمرا: %s" % (
                "SNR بائیں %s dB، دائیں %s dB" % (au.get("snr_left_db"), au.get("snr_right_db")),
                au.get("note", "—"), cam.get("note", "—"))
        out.append(finding("avtest", "سپیکر / مائیک / کیمرا / فنگر پرنٹ", WARN if probs else OK,
                           ("؛ ".join(probs) + "۔ " if probs else "سپیکر، مائیک، کیمرا ٹھیک۔ ") + fpt + auto,
                           "AV issues %d" % len(probs)))
    inp = hw.get("input")
    if inp is None:
        out.append(finding("inputdev", "کی بورڈ / ٹچ پیڈ (ڈیوائس چیک)", NA, "ٹیسٹ نہیں چلا"))
    else:
        probs = []
        if inp.get("keyboards", 0) < 1:
            probs.append("کی بورڈ ڈیوائس نہیں ملی")
        if mode == "laptop" and inp.get("touchpads", 0) < 1:
            probs.append("ٹچ پیڈ ڈیوائس نہیں ملی")
        elif mode == "laptop" and not inp.get("fallback") and not inp.get("touchpad_scroll2"):
            probs.append("ٹچ پیڈ دو انگلی اسکرول ظاہر نہیں کر رہا")
        info = "کی بورڈ: %s | ٹچ پیڈ: %s (ٹیپ: %s، دو انگلی اسکرول: %s)" % (
            inp.get("keyboards", 0), inp.get("touchpads", 0), "ہاں" if inp.get("touchpad_tap") else "نہیں",
            "ہاں" if inp.get("touchpad_scroll2") else "نہیں")
        out.append(finding("inputdev", "کی بورڈ / ٹچ پیڈ (ڈیوائس چیک)", WARN if probs else OK,
                           ("؛ ".join(probs) + "۔ " if probs else "") + info
                           + "۔ (کیز خود دبنے کا ٹیسٹ صرف مکمل موڈ میں ہوتا ہے)", "Input devices %d problems" % len(probs)))
    pa = hw.get("photoai")
    try:
        import vision
        flags, notes = vision.photo_summary(pa) if pa else ([], [])
    except ImportError:
        flags, notes = [], []
    if pa and pa.get("photos") and any("error" not in v for v in pa["photos"].values()):
        if flags:
            out.append(finding("photoai", "تصاویر کا خودکار AI جائزہ", WARN,
                               "AI (%s) کو یہ نظر آیا: %s۔ یہ چھوٹے ماڈل کا اندازہ ہے، تصویر خود دیکھ کر تصدیق کریں۔ %s" % (
                                   pa.get("model"), "، ".join(flags), " ".join(notes)), "Photo AI: " + ",".join(flags)))
        else:
            out.append(finding("photoai", "تصاویر کا خودکار AI جائزہ", OK,
                               "AI (%s) کو کوئی نمایاں خراش/ڈینٹ/ٹوٹ پھوٹ نظر نہیں آئی (اندازہ)۔ %s" % (pa.get("model"), " ".join(notes)),
                               "Photo AI: nothing obvious"))
    else:
        out.append(finding("photoai", "تصاویر کا خودکار AI جائزہ", NA, "تصاویر نہیں ملیں یا ویژن ماڈل دستیاب نہیں"))
    usb = hw.get("usb")
    if usb and usb.get("ports"):
        probs = []
        for pt in usb["ports"]:
            if not pt.get("found"):
                probs.append("پورٹ %s میں ڈیوائس نہیں ملی (خراب پورٹ؟)" % pt.get("n"))
            elif usb.get("stick_usb3") and (pt.get("speed") or 0) <= 480:
                probs.append("پورٹ %s صرف USB 2.0 رفتار (480M) پر چلی" % pt.get("n"))
        info = " | ".join("پورٹ %s: %s" % (pt.get("n"), ("%sM" % pt["speed"]) if pt.get("found") else "—")
                          for pt in usb["ports"])
        out.append(finding("usbports", "USB پورٹس کا اصل ٹیسٹ", WARN if probs else OK,
                           ("؛ ".join(probs) + "۔ " if probs else "سب پورٹس چلیں۔ ") + info, "USB port issues %d" % len(probs)))
    else:
        out.append(finding("usbports", "USB پورٹس کا اصل ٹیسٹ", NA, "ٹیسٹ نہیں چلا"))
    return out


MANUAL_QUESTIONS = [
    ("q1", "باڈی پر خراش / ڈینٹ", "باڈی پر خراش/ڈینٹ: لیپ ٹاپ گرا ہوا یا سخت استعمال ہوا ہو سکتا ہے، قیمت کم ہونی چاہیے۔"),
    ("q2", "ہنجز ڈھیلے / آواز", "ہنجز ڈھیلے/آواز: ہنج یا اسکرین کیبل ٹوٹنے کا خطرہ، مرمت مہنگی ہو سکتی ہے۔"),
    ("q3", "نیچے کے اسکرو پر اسٹیکر پھٹا", "اسٹیکر پھٹا ہوا: لیپ ٹاپ پہلے کھولا جا چکا ہے، پرزے بدلے ہو سکتے ہیں۔"),
    ("q4", "چارجر کی تار کٹی / جوڑ", "چارجر کی تار کٹی/جوڑ: چارجر خراب یا غیر اصل ہو سکتا ہے، شارٹ سرکٹ کا خطرہ۔"),
    ("q5", "کی بورڈ کے بٹن سخت", "کی بورڈ کے بٹن سخت: مائع گرنے یا کی ٹوٹنے کا امکان۔"),
    ("q6", "اسکرین کے کناروں سے روشنی", "کناروں سے روشنی: بیک لائٹ بلیڈ، پینل یا فریم کا مسئلہ۔ اسکرین بدلی ہو سکتی ہے۔"),
    ("q7", "پنکھے سے عجیب آواز", "پنکھے کی آواز: بیئرنگ خراب یا دھول، پنکھا/تھرمل پیسٹ بدلنا پڑ سکتا ہے۔"),
]


DESKTOP_QUESTIONS = [
    ("q1", "کیس پر ڈینٹ / زنگ / ٹوٹ پھوٹ", "کیس پر ڈینٹ/زنگ: پی سی گرا یا نمی میں رہا ہو سکتا ہے، قیمت کم ہونی چاہیے۔"),
    ("q2", "کیس کے اسکرو / سیل کھلے ہوئے", "اسکرو/سیل کھلے: پی سی پہلے کھولا جا چکا ہے، پرزے بدلے یا نکالے گئے ہو سکتے ہیں۔"),
    ("q3", "پاور سپلائی سے جلنے کی بو / بھنبھناہٹ", "PSU سے بو/آواز: پاور سپلائی خراب ہو سکتی ہے، پورا سسٹم جل سکتا ہے، فوراً بدلوائیں۔"),
    ("q4", "آگے/پیچھے کی کوئی پورٹ ڈھیلی یا خراب", "پورٹ ڈھیلی/خراب: مدر بورڈ یا فرنٹ پینل کی مرمت درکار ہو سکتی ہے۔"),
    ("q5", "پنکھوں سے عجیب آواز", "پنکھے کی آواز: بیئرنگ خراب یا دھول، پنکھا/تھرمل پیسٹ بدلنا پڑ سکتا ہے۔"),
    ("q6", "اسکرین / مانیٹر میں لائن، دھبہ یا روشنی کا اخراج", "ڈسپلے خرابی: آل اِن ون میں پینل بدلنا مہنگا ہوتا ہے۔"),
    ("q7", "اندر بہت دھول، گندگی یا پانی/زنگ کے نشان", "اندر گندگی/پانی کے نشان: پرزے خراب ہونے یا شارٹ کا خطرہ۔"),
]


def questions_for(mode):
    return DESKTOP_QUESTIONS if mode == "desktop" else MANUAL_QUESTIONS


def check_manual(manual, mode="laptop"):
    """The 7 yes/no answers. 'yes' means a problem."""
    ans = manual.get("answers", {})
    out = []
    for key, label, _impact in questions_for(mode):
        v = ans.get(key)
        if v is None:
            out.append(finding(key, label, NA, "جواب نہیں دیا گیا"))
        elif v:
            out.append(finding(key, label, WARN, "جی ہاں، مسئلہ موجود ہے", "Manual: " + label))
        else:
            out.append(finding(key, label, OK, "نہیں، مسئلہ نہیں", "Manual ok"))
    return out


# ----------------------------------------------------------------------------
# Evaluation, value calculator, verdict
# ----------------------------------------------------------------------------
def evaluate(raw, manual=None, hw=None, mode=None):
    manual = manual or {}
    hw = hw or {}
    mode = mode or detect_mode(raw, manual)
    p = parse_all(raw)
    f = [
        check_serial(p, manual, mode, raw.get("dmi_chassis", "")), check_cpu(p, manual), check_ram(p, manual), check_ssd(p, manual),
        check_battery(p, manual), check_board(p, manual, mode), check_display(p, manual),
        check_gpu(p, manual, raw), check_ports(p, manual, raw), check_thermal(p, manual, raw),
        check_osdate(p, manual, raw), check_unsafe(p, manual), check_charger(p, manual),
        check_windows(p, manual, raw), check_mfgdate(p, manual), check_diskspeed(p, raw),
        check_ramtest(raw), check_sticker(p, manual), check_selftest(raw), check_security(p, raw, mode),
        check_prevdata(raw, manual),
    ]
    for i, extra in enumerate(raw.get("extra_smart") or [], start=2):
        fx = check_ssd(p, manual, parse_smart(extra.get("smart", ""), extra.get("nvme", "")),
                       "ssd%d" % i, "ڈسک %d (%s)" % (i, extra.get("dev", "")))
        if fx["status"] != NA:
            f.append(fx)
    f += check_hw(hw, mode)
    f += check_manual(manual, mode)
    for key, note in buyer_notes(p, raw):
        for x in f:
            if x["key"] == key:
                x["detail"] += " | " + note
    aio = "all in one" in parse_chassis(raw.get("dmi_chassis", "")).lower()
    f = [x for x in f if x["key"] not in INAPPLICABLE[mode]
         and not (mode == "desktop" and x["key"] == "display" and not aio)]
    known = [x for x in f if x["status"] != NA]
    total_all = sum(x["weight"] for x in f)
    total = sum(x["weight"] for x in known)
    loss = sum(x["weight"] * LOSS[x["status"]] for x in known)
    score = round(100 * (1 - loss / total)) if total else None
    coverage = total / total_all if total_all else 0
    crit_keys = CRITICAL if mode == "laptop" else CRITICAL_DESKTOP
    critical = [x for x in f if (x["key"] in crit_keys or x["key"].startswith("ssd")) and x["status"] == BAD]
    if p["cpu"]["hypervisor"]:
        score = None
        verdict, reason = "NA", "یہ ورچوئل مشین ہے، اصل لیپ ٹاپ نہیں؛ یہ صرف سافٹ ویئر ٹیسٹ ہے"
    elif coverage < 0.5 or score is None:
        score = None
        verdict, reason = "NA", "ڈیٹا بہت کم ملا (%d%%)، فیصلہ نہیں ہو سکتا" % round(coverage * 100)
    elif critical:
        verdict = "NO"
        reason = "سنگین خرابی: " + "، ".join(x["purza"] for x in critical)
    elif score < 65:
        verdict, reason = "NO", "اسکور %d/100 ہے، بہت سی خرابیاں/شکوک" % score
    else:
        verdict = "YES"
        reason = "اسکور %d/100 اور کوئی سنگین خرابی نہیں" % score
        if any(x["status"] == WARN for x in f):
            reason += "؛ شک والے پرزوں پر قیمت کم کروائیں"
    return {"parsed": p, "findings": f, "mode": mode, "score": score, "coverage": round(coverage * 100),
            "verdict": verdict, "reason": reason}


VERDICT_TEXT = {"YES": "خریدیں (KHAREEDEN)", "NO": "ہرگز نہ خریدیں (HARGIZ NA KHAREEDEN)",
                "NA": "فیصلہ نہیں ہو سکتا (DATA KAM)",
                "NEG": "قیمت کم کروائیں (NEGOTIATE)"}


MANUAL_CUTS = {
    "laptop": (("q1", 5, "باڈی پر خراش/ڈینٹ"), ("q2", 6, "ہنجز ڈھیلے"), ("q3", 4, "لیپ ٹاپ پہلے کھلا ہوا"),
               ("q5", 2, "کی بورڈ کے بٹن سخت"), ("q6", 5, "اسکرین سے روشنی کا اخراج"), ("q7", 3, "پنکھے کی آواز")),
    "desktop": (("q1", 4, "کیس پر ڈینٹ/زنگ"), ("q2", 4, "پی سی پہلے کھلا ہوا"), ("q3", 10, "پاور سپلائی کا مسئلہ"),
                ("q4", 3, "پورٹس خراب"), ("q5", 3, "پنکھے کی آواز"), ("q6", 5, "ڈسپلے کی خرابی"),
                ("q7", 4, "اندر گندگی/نمی کے نشان")),
}


def value_calc(findings, manual, mode="laptop"):
    """Pakistan market value estimate. Needs the buyer's own 'base price' (same model, perfect)."""
    by = {x["key"]: x for x in findings}
    cuts = []

    def cut(pct, why):
        cuts.append((pct, why))

    b = by.get("battery")
    if b and b["status"] == BAD:
        cut(15, "بیٹری ختم / بہت کمزور")
    elif b and b["status"] == WARN:
        cut(8, "بیٹری کمزور")
    s = by.get("ssd")
    if s and s["status"] == BAD:
        cut(15, "SSD کی حالت خراب / زیادہ استعمال")
    elif s and s["status"] == WARN:
        cut(5, "SSD کافی استعمال شدہ")
    for key, pct, why in MANUAL_CUTS[mode]:
        if by.get(key) and by[key]["status"] == WARN:
            cut(pct, why)
    c = by.get("charger")
    if mode == "laptop" and ((c and c["status"] == BAD) or (by.get("q4") and by["q4"]["status"] == WARN)):
        cut(3, "چارجر مسئلہ (نیا اصل چارجر خریدنا پڑے گا)")
    for key, pct, why in (("serial", 10, "سیریل/بورڈ کے شکوک"), ("display", 4, "اسکرین بدلی ہوئی لگتی ہے"),
                          ("thermal", 6, "گرمی کا مسئلہ (پیسٹ/پنکھا)"), ("ram", 3, "RAM کا مسئلہ"),
                          ("sticker", 10, "اسٹیکر اور سافٹ ویئر سیریل نہیں ملتے")):
        if by.get(key) and by[key]["status"] in (WARN, BAD):
            cut(pct if by[key]["status"] == BAD else pct // 2 or 1, why)
    total = min(sum(pct for pct, _ in cuts), 60)
    base, ask = manual.get("base_price"), manual.get("asking_price")
    res = {"cuts": cuts, "total_pct": total, "base": base, "asking": ask, "fair": None, "over": None}
    if base:
        fair = int(round(base * (1 - total / 100.0) / 500.0)) * 500
        res["fair"] = fair
        if ask:
            res["over"] = int(ask) - fair
    return res


def value_lines(v):
    lines = []
    for pct, why in v["cuts"]:
        lines.append("• %s: تقریباً %d%% کمی" % (why, pct))
    if not v["cuts"]:
        lines.append("• کوئی نمایاں کمی نہیں بنتی")
    lines.append("کل کمی (اندازہ): %d%%" % v["total_pct"])
    if v["fair"]:
        lines.append("اس حالت میں اندازاً مناسب قیمت: Rs %s سے زیادہ نہیں (آپ کی دی ہوئی بنیادی قیمت Rs %s کے حساب سے)"
                     % ("{:,}".format(v["fair"]), "{:,}".format(int(v["base"]))))
        if v["asking"]:
            if v["over"] > 0:
                lines.append("دکاندار Rs %s مانگ رہا ہے، یعنی تقریباً Rs %s زیادہ"
                             % ("{:,}".format(int(v["asking"])), "{:,}".format(v["over"])))
            else:
                lines.append("دکاندار کی قیمت Rs %s اس اندازے کے اندر ہے" % "{:,}".format(int(v["asking"])))
    else:
        lines.append("مارکیٹ ریٹ کا ڈیٹا آف لائن نہیں ہوتا۔ اسی ماڈل کی بہترین حالت کی قیمت (OLX/دکان) درج کریں تو رقم نکل آئے گی۔")
    return lines


# ----------------------------------------------------------------------------
# AI explanation (Ollama). Failure is fine: the report works without it.
# ----------------------------------------------------------------------------
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
PREFERRED_MODELS = ["qwen3:8b", "qwen2.5:7b", "qwen2.5:3b"]


def _ollama(path, payload=None, timeout=10):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(OLLAMA_URL + path, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def ollama_alive():
    try:
        _ollama("/api/tags", timeout=3)
        return True
    except Exception:
        return False


def ensure_ollama():
    """If Ollama is not running: 'ollama serve', wait 5 s, retry (twice)."""
    if ollama_alive():
        return True
    if os.environ.get("AUDIT_NO_SERVE"):
        return False
    try:
        subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return False
    for _ in range(2):
        time.sleep(5)
        if ollama_alive():
            return True
    return False


def ram_gb():
    try:
        with open("/proc/meminfo") as fh:
            return int(fh.readline().split()[1]) / 1024.0 / 1024.0
    except (OSError, ValueError, IndexError):
        return 0.0


def pick_model(forced=None, installed=None, ram=None):
    """Text model by the RAM of THIS machine: 10 GB+ -> best installed (qwen3:8b), else the small one."""
    if installed is None:
        try:
            installed = [m["name"] for m in _ollama("/api/tags", timeout=5).get("models", [])]
        except Exception:
            return None
    want = forced or os.environ.get("AUDIT_MODEL")
    if want and want in installed:
        return want
    ram = ram_gb() if ram is None else ram
    order = PREFERRED_MODELS if ram >= 10 else ["qwen3:4b", "qwen2.5:3b", "qwen2.5:1.5b", "qwen2.5:7b", "qwen3:8b"]
    for m in order:
        if m in installed:
            return m
    text_only = [m for m in installed if not re.search(r"vl|moondream|llava", m)]
    return text_only[0] if text_only else None


def build_prompt(result, manual, meta):
    lines = []
    for x in result["findings"]:
        if x["status"] != NA:
            lines.append("- %s [%s]: %s" % (x["purza"], STATUS_PLAIN[x["status"]], x["detail"]))
    return (
        "تم ایک سخت مگر منصف ہارڈویئر آڈیٹر ہو۔ نیچے Python کے اصولوں کا نتیجہ ہے۔ "
        "تم کوئی نیا عدد نہیں گھڑو گے، کوئی فیصلہ نہیں بدلو گے، اور جہاں ثبوت پکا نہیں وہاں 'ہو سکتا ہے' لکھو گے۔\n\n"
        "صرف اردو میں، مختصر لکھو:\n"
        "1) خلاصہ: 3 جملے۔\n"
        "2) دکاندار کیا چھپا سکتا ہے: صرف ⚠️/❌ والے پرزوں پر، بلٹ پوائنٹس۔\n"
        "3) خریدار دکاندار سے کیا 3 سوال پوچھے۔\n\n"
        "لیپ ٹاپ: %s %s | اسکور: %s/100 | فیصلہ: %s\n\nنتائج:\n%s\n\nدکاندار کا دعویٰ: %s، سال %s"
        % (meta["manufacturer"], meta["model"], result["score"], VERDICT_TEXT[result["verdict"]],
           "\n".join(lines), manual.get("claimed_condition") or "نامعلوم", manual.get("claimed_year") or "نامعلوم"))


def ai_explain(result, manual, meta, forced_model=None):
    """Returns Urdu text or None."""
    if not ensure_ollama():
        return None
    model = pick_model(forced_model)
    if not model:
        return None
    payload = {"model": model, "prompt": build_prompt(result, manual, meta), "stream": False,
               "think": False, "keep_alive": 0, "options": {"temperature": 0.2, "num_ctx": 8192}}
    for attempt in range(2):
        try:
            txt = _ollama("/api/generate", payload, timeout=900).get("response", "")
            txt = re.sub(r"<think>.*?</think>", "", txt, flags=re.S).strip()
            if txt:
                return "(ماڈل: %s)\n\n%s" % (model, txt)
        except Exception:
            time.sleep(5)
    return None


# ----------------------------------------------------------------------------
# Report building
# ----------------------------------------------------------------------------
def score_text(score):
    return "%s/100" % score if score is not None else "نامکمل ڈیٹا"


def md_cell(s):
    return str(s).replace("|", "/").replace("\n", " ")


def meta_of(p, raw, mode="laptop"):
    s = p["system"]
    serial = s.get("Serial Number", "")
    safe = re.sub(r"[^A-Za-z0-9]", "", serial) if serial and not is_placeholder(serial) else "UNKNOWN"
    return {"manufacturer": s.get("Manufacturer", "—"), "model": s.get("Product Name", "—"),
            "serial": serial or "—", "serial_safe": safe or "UNKNOWN", "date": today().isoformat(),
            "mode": mode, "mode_name": MODE_NAME[mode], "chassis": parse_chassis(raw.get("dmi_chassis", "")) or "—"}


def raw_fingerprint(raw):
    """SHA-256 of the raw data: proves later that the report was made from this exact data."""
    blob = json.dumps(raw, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def build_report(raw, manual, hw, ai_text=None, result=None, mode=None):
    result = result or evaluate(raw, manual, hw, mode)
    p, fl = result["parsed"], result["findings"]
    mode = result["mode"]
    meta = meta_of(p, raw, mode)
    val = value_calc(fl, manual, mode)
    hidden = ["%s: %s" % (x["purza"], x["detail"]) for x in fl if x["status"] in (WARN, BAD) and not x["key"].startswith("q")]
    impacts = {k: imp for k, _l, imp in questions_for(mode)}
    manual_lines = []
    for x in fl:
        if x["key"] in impacts:
            manual_lines.append(("%s: %s" % (x["purza"], "ہاں، " + impacts[x["key"]] if x["status"] == WARN else "نہیں"))
                                if x["status"] != NA else "%s: جواب نہیں دیا" % x["purza"])
    disclaimer = ("یہ رپورٹ سافٹ ویئر کے پڑھے ہوئے ڈیٹا اور اصولوں پر مبنی اندازہ ہے، قانونی ثبوت نہیں۔ "
                  "شک والی چیزوں کی دکاندار سے وضاحت لیں۔")
    data = {"meta": meta, "score": result["score"], "coverage": result["coverage"],
            "verdict": result["verdict"], "verdict_text": VERDICT_TEXT[result["verdict"]], "reason": result["reason"],
            "findings": [{**x, "status_label": STATUS_LABEL[x["status"]], "status_plain": STATUS_PLAIN[x["status"]],
                          "risk": RISK_LABEL[x["status"]]} for x in fl],
            "hidden": hidden or ["کوئی نمایاں چھپی ہوئی خرابی نہیں ملی (یہ مکمل ضمانت نہیں)"],
            "manual_lines": manual_lines, "value_lines": value_lines(val), "ai_text": ai_text,
            "disclaimer": disclaimer, "raw_sha256": raw_fingerprint(raw),
            "brand": {"en": BRAND_EN, "ur": BRAND_UR, "product": PRODUCT_EN}}
    return data


def render_markdown(d):
    m = d["meta"]
    out = ["# %s | فرانزک آڈیٹر پرو" % BRAND_UR, "", "**%s**" % PRODUCT_EN, "",
           "**قسم:** %s (%s) | **ماڈل:** %s %s | **سیریل:** %s | **تاریخ:** %s"
           % (m["mode_name"], m["chassis"], m["manufacturer"], m["model"], m["serial"], m["date"]),
           "", "**اسکور:** %s (ڈیٹا کوریج %s%%)" % (score_text(d["score"]), d["coverage"]), "",
           "| پرزہ | حیثیت | تفصیل (اصل نمبرز کے ساتھ) | خطرے کی سطح |", "|---|---|---|---|"]
    for x in d["findings"]:
        out.append("| %s | %s | %s | %s |" % (md_cell(x["purza"]), x["status_label"], md_cell(x["detail"]), x["risk"]))
    out += ["", "## 1) دکاندار نے کیا کیا چھپایا ہو سکتا ہے؟", ""] + ["- " + h for h in d["hidden"]]
    out += ["", "## 2) ہاتھ سے چیک لسٹ کا نتیجہ", ""] + ["- " + h for h in d["manual_lines"]]
    out += ["", "## 3) اصل مارکیٹ ویلیو کیلکیولیٹر (اندازہ)", ""] + d["value_lines"]
    out += ["", "## 4) حتمی فیصلہ", "", "**%s**" % d["verdict_text"], "", d["reason"]]
    if d.get("ai_text"):
        out += ["", "## AI کی وضاحت (صرف تشریح، فیصلہ اوپر والے اصولوں کا ہے)", "", d["ai_text"]]
    out += ["", "---", d["disclaimer"], "",
            "ڈیٹا کی ڈیجیٹل فنگر پرنٹ (SHA-256): `%s`" % d["raw_sha256"][:32], ""]
    return "\n".join(out)


# ----------------------------------------------------------------------------
# main
# ----------------------------------------------------------------------------
def load_json(path):
    if not path:
        return {}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError) as exc:
        print("Warning: cannot read %s (%s)" % (path, exc), file=sys.stderr)
        return {}


def run(args):
    if args.detect_mode:
        quick = {"dmi_chassis": sh(SUDO + "dmidecode -t chassis"), "upower": sh("upower -d"),
                 "battery_uevent": read_uevent("/sys/class/power_supply/BAT*/uevent")}
        print(detect_mode(quick))
        return 0
    os.makedirs(args.out, exist_ok=True)
    manual = load_json(args.manual)
    hw = {}
    for path in args.hw or []:
        hw.update(load_json(path))
    if args.mock:
        raw = load_json(args.mock)
    else:
        print("ڈیٹا جمع ہو رہا ہے ... (stress test میں %d سیکنڈ لگیں گے)" % args.stress_secs)
        raw = collect_raw(args.stress_secs, args.skip_net)
    photo_dir = args.photos or args.out
    if not args.no_vision:
        try:
            import vision
            if any(os.path.exists(os.path.join(photo_dir, "Photo_%s.jpg" % k)) for k in vision.PHOTO_KEYS):
                print("تصاویر کا خودکار تجزیہ (OCR + AI ویژن) ...")
                if not args.no_ai:
                    ensure_ollama()
                dmi = kv(raw.get("dmi_system", "")).get("Serial Number", "")
                analysis = vision.analyze_photos(photo_dir, dmi, use_vision=not args.no_ai)
                hw["photoai"] = analysis
                ser = analysis.get("serial") or {}
                if not manual.get("sticker_serial") and (ser.get("matched") or ser.get("best")):
                    manual["sticker_source"] = "ocr"
                    if ser.get("matched"):      # sticker text equals (or is one OCR slip from) the BIOS serial
                        manual["sticker_serial"] = dmi
                        manual["sticker_ocr_read"] = ser["matched"]
                    else:
                        manual["sticker_serial"] = ser.get("best")
        except ImportError:
            pass
    result = evaluate(raw, manual, hw, None if args.mode == "auto" else args.mode)
    meta = meta_of(result["parsed"], raw, result["mode"])
    ai_text = None
    if not args.no_ai:
        print("AI سے وضاحت لی جا رہی ہے ... (چند منٹ لگ سکتے ہیں)")
        ai_text = ai_explain(result, manual, meta, args.model)
        if not ai_text:
            print("AI دستیاب نہیں، رپورٹ بغیر AI تشریح کے بن رہی ہے۔")
    data = build_report(raw, manual, hw, ai_text, result)
    with open(os.path.join(args.out, "Hardware_Report_Ultra.md"), "w", encoding="utf-8") as fh:
        fh.write(render_markdown(data))
    with open(os.path.join(args.out, "report.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(args.out, "Raw_Data.json"), "w", encoding="utf-8") as fh:
        fh.write(safeio.redact(json.dumps(raw, ensure_ascii=False, indent=2, default=str)))
    if args.history:
        new = not os.path.exists(args.history)
        with open(args.history, "a", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            if new:
                w.writerow(["date", "mode", "manufacturer", "model", "serial", "score", "verdict", "folder"])
            m = data["meta"]
            w.writerow([m["date"], m["mode"], m["manufacturer"], m["model"], m["serial"],
                        "" if data["score"] is None else data["score"], data["verdict"], os.path.abspath(args.out)])
    print("اسکور: %s | %s" % (score_text(data["score"]), data["verdict_text"]))
    print("رپورٹ: %s" % os.path.join(args.out, "Hardware_Report_Ultra.md"))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Laptop Forensic Auditor Pro")
    ap.add_argument("--out", default="Reports")
    ap.add_argument("--manual", help="manual.json (checklist answers + claims)")
    ap.add_argument("--hw", action="append", help="hardware test result json (repeatable)")
    ap.add_argument("--mock", help="raw.json to use instead of the real machine")
    ap.add_argument("--mode", choices=["auto", "laptop", "desktop"], default="auto",
                    help="machine type (auto = from DMI chassis / battery)")
    ap.add_argument("--detect-mode", action="store_true", help="print laptop|desktop and exit")
    ap.add_argument("--history", help="CSV file to append one summary line per audit")
    ap.add_argument("--photos", help="folder with Photo_Front/Back/Bottom/Serial.jpg (default: --out)")
    ap.add_argument("--no-vision", action="store_true", help="skip OCR / vision analysis of the photos")
    ap.add_argument("--no-ai", action="store_true")
    ap.add_argument("--model", help="force an Ollama model name")
    ap.add_argument("--stress-secs", type=int, default=90)
    ap.add_argument("--skip-net", action="store_true", help="skip the WiFi speed test")
    return run(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
