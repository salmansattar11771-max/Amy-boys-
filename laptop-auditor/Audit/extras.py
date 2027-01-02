#!/usr/bin/env python3
"""Extra read-only checks after the main audit: network, firmware, RAM, compare, signature."""
import argparse, csv, json, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import audit  # noqa: E402
import pro  # noqa: E402
import more  # noqa: E402
import batch1  # noqa: E402
import batch2  # noqa: E402
import firmware  # noqa: E402
import winforensics  # noqa: E402
import deep  # noqa: E402
import toolbox  # noqa: E402
import reinstall  # noqa: E402


def cmd(args, timeout=60):
    if not shutil.which(args[0]):
        return None, ""
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, errors="replace")
        return r.returncode, r.stdout + r.stderr
    except (OSError, subprocess.TimeoutExpired):
        return None, ""


def parse_ethtool(text):
    speed = re.search(r"^\s*Speed:\s*(\d+)Mb/s", text, re.M)
    modes = re.search(r"Supported link modes:(.*?)(?:\n\s*Supported pause|\Z)", text, re.S)
    top = max([int(x) for x in re.findall(r"(\d+)base", modes.group(1))] or [0]) if modes else 0
    now = int(speed.group(1)) if speed else 0
    half = bool(re.search(r"Duplex:\s*Half", text))
    status = "na" if not now else ("warn" if half or now < min(top, 1000) else "ok")
    return status, "speed %s / max %s Mb/s%s" % (now or "?", top or "?", ", half duplex" if half else "")


def hardware_notes(raw):
    rows = [("SSD write speed", "na", "SKIPPED - read-safe mode: drive par kuch nahi likhte (sirf read speed)")]
    wifi = raw.get("lspci_all", "")
    has_bt = "Bluetooth" in raw.get("rfkill", "") or "Bluetooth" in raw.get("lsusb", "")
    if re.search(r"9260|Thunder Peak|9x6x", wifi) and not has_bt:
        blocked = "Hard blocked: yes" in raw.get("rfkill", "")
        rows.append(("Bluetooth", "na", "nahi mila%s. Check: rfkill list, btusb driver, BIOS wireless switch, card"
                     % (" (rfkill: HARD BLOCKED)" if blocked else "")))
    return rows


def nic_checks(root="/sys/class/net"):
    out = []
    for n in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        if n.startswith(("en", "eth")):
            if not more.carrier(n, root):
                out.append(("Ethernet " + n, "na", "Ethernet cable not plugged in (LAN cable laga kar test karein)"))
                continue
            status, detail = parse_ethtool(cmd(["ethtool", n])[1])
            out.append(("Ethernet " + n, status, detail))
    return out or [("Ethernet", "na", "port nahi mila")]


def firmware_check():
    code, text = cmd(["fwupdmgr", "security", "--force"], 120)
    m = re.search(r"HSI:\s*(\d)", text)
    if code is None or not m:
        return ("Firmware security (HSI)", "na", "fwupdmgr se data nahi mila")
    bad = "!" in text or m.group(1) == "0"
    return ("Firmware security (HSI)", "warn" if bad else "ok", "HSI:%s (BIOS settings check karein)" % m.group(1))


def safe_ram_mb(available_mb):
    """Always leave 1.5 GB free so the live session does not die."""
    mb = int(available_mb) - 1536
    return mb if mb >= 256 else 0


def ram_deep():
    with open("/proc/meminfo") as fh:
        avail = int(re.search(r"MemAvailable:\s+(\d+)", fh.read()).group(1)) / 1024
    mb = safe_ram_mb(avail)
    if not mb or not shutil.which("memtester"):
        return ("Deep RAM test", "na", "skip: memtester ya khali RAM nahi")
    sudo = [] if os.geteuid() == 0 else ["sudo", "-n"]
    code, text = cmd(sudo + ["memtester", "%dM" % mb, "1"], 3600)
    if code == 0:
        return ("Deep RAM test", "ok", "%d MB, 1 pass, koi error nahi" % mb)
    if "FAILURE" in text or (code is not None and code & 6):
        return ("Deep RAM test", "bad", "%d MB test me RAM error" % mb)
    return ("Deep RAM test", "na", "test poora nahi chala")


def fingerprint_parts(raw):
    p = audit.parse_all(raw)
    ssd, edid = p.get("ssd") or {}, p.get("edid") or {}
    bat = p.get("battery") or {}
    return {
        "Machine serial": p["system"].get("Serial Number"),
        "BIOS version": p["bios"].get("Version"),
        "CPU": p["cpu"].get("model"),
        "GPU/network hardware": sorted(x for x in raw.get("lspci", "").splitlines() if "VGA" in x or "Ethernet" in x or "Network" in x),
        "RAM": sorted("%s/%s" % (r.get("size_mb"), r.get("serial")) for r in p.get("ram") or []),
        "SSD": "%s/%s" % (ssd.get("model"), ssd.get("serial")),
        "Battery design Wh": bat.get("design_wh"),
        "Display": {k: v for k, v in edid.items() if k != "connector"},
    }


def compare(old_raw, new_raw):
    old, new = fingerprint_parts(old_raw), fingerprint_parts(new_raw)
    changed = [k for k in new if old.get(k) != new[k]]
    if "Machine serial" in changed:
        return [("Purani report se muqabla", "warn", "serial alag hai: shayad doosri machine")]
    if changed:
        return [("Purani report se muqabla", "warn", "badla hua: " + ", ".join(changed))]
    return [("Purani report se muqabla", "ok", "koi purza badla hua nahi mila")]


def sign(folder, keydir):
    """Ed25519 signature over report.json, passport.json and the PDF(s), via openssl."""
    if not shutil.which("openssl"):
        return False
    os.makedirs(keydir, exist_ok=True)
    key, pub = os.path.join(keydir, "shop_private.pem"), os.path.join(keydir, "shop_public.pem")
    if not os.path.exists(key):
        if cmd(["openssl", "genpkey", "-algorithm", "ed25519", "-out", key])[0] != 0:
            return False
    cmd(["openssl", "pkey", "-in", key, "-pubout", "-out", pub])
    shutil.copy(pub, os.path.join(folder, "shop_public.pem"))
    names = [n for n in os.listdir(folder) if n in ("report.json", "passport.json") or n.endswith(".pdf")]
    return bool(names) and all(cmd(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", key, "-in",
                   os.path.join(folder, n), "-out", os.path.join(folder, n + ".sig")])[0] == 0 for n in names)


def verify(path, pub):
    return cmd(["openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", pub,
                "-in", path, "-sigfile", path + ".sig"])[0] == 0


def audit_raw(folder):
    try:
        with open(os.path.join(folder, "Raw_Data.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def merge_manual(folder, keydir=os.path.join(HERE, "keys")):
    """Fold manual_checks.json into report, passport, QR, Markdown, Extras.md and history (before the PDF)."""
    path = os.path.join(folder, "report.json")
    with open(path, encoding="utf-8") as fh:
        old = json.load(fh)["extras"]
    batch1.apply(folder, old["rows"], keydir, use_ai=False)
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    data["extras"].update({k: old[k] for k in ("windows_history", "disks", "urdu", "investigator", "ai") if k in old})
    if data["extras"].get("signed_qr") is False:
        print("WARNING: QR sign nahi hua")
    if old.get("urdu"):
        data["extras"]["urdu"] = batch2.ADVICE_UR[data["extras"]["risk"]]
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    p_path = os.path.join(folder, "passport.json")
    with open(p_path, encoding="utf-8") as fh:
        passport = json.load(fh)
    passport["hardware"]["disks"] = old.get("disks")
    passport["windows_history"] = old.get("windows_history")
    with open(p_path, "w", encoding="utf-8") as fh:
        json.dump(passport, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(folder, "Hardware_Report_Ultra.md"), "w", encoding="utf-8") as fh:
        fh.write(audit.render_markdown(data))
    with open(os.path.join(folder, "Extras.md"), "a", encoding="utf-8") as fh:
        fh.write("\n## Final faisla (auto + manual)\n\n%s | score %s | risk %s\n%s\n" % (
            data["verdict_text"], data["score"], data["extras"]["risk"], data["extras"]["manual"]))
    root = os.path.dirname(os.path.abspath(folder))
    update_history(root, os.path.abspath(folder), data)
    pro.dashboard(root)
    batch2.fleet(root)
    return data


RULESET = "2027.01"
HISTORY_EXTRA = ["coverage_pct", "risk", "manual_status", "score_reason", "ruleset_version"]


def update_history(root, folder, data):
    """Adds the audit columns to history.csv (older rows stay empty) and says why a score changed."""
    path = os.path.join(root, "history.csv")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8", newline="") as fh:
        table = list(csv.reader(fh))
    width = 8 + len(HISTORY_EXTRA)
    table = [row + [""] * (width - len(row)) for row in table]
    table[0][8:] = HISTORY_EXTRA
    for i, row in enumerate(table[1:], 1):
        if row[7] != folder:
            continue
        before = next((r for r in reversed(table[1:i]) if r[4] == row[4]), None)
        lost = ["%s:%s" % (f["key"], f["status"]) for f in data["findings"] if f["status"] in ("warn", "bad")]
        why = "abhi kam number: " + (" ".join(lost) or "koi nahi")
        if before:
            why = "pichla score %s, ab %s; %s" % (before[5], data["score"], why)
        row[5], row[6] = "" if data["score"] is None else data["score"], data["verdict"]
        row[8:] = [data.get("coverage_pct"), data["extras"]["risk"], data.get("manual_status"), why, RULESET]
    with open(path, "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows(table)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Extra checks. --soak is in MINUTES (1-60).")
    ap.add_argument("folder", nargs="?", help="report folder")
    ap.add_argument("--ram-deep", action="store_true")
    ap.add_argument("--soak", type=int, metavar="MINUTES", help="CPU+RAM soak length in minutes")
    ap.add_argument("--gpu", action="store_true")
    ap.add_argument("--lock-check", action="store_true")
    ap.add_argument("--net-peer")
    ap.add_argument("--urdu", action="store_true")
    ap.add_argument("--vkmark", action="store_true")
    ap.add_argument("--gpu-burn", action="store_true")
    ap.add_argument("--computrace", choices=["disabled-permanent", "disabled", "enabled"])
    ap.add_argument("--adb", action="store_true")
    ap.add_argument("--sync-url")
    ap.add_argument("--vram", action="store_true", help="5 minute GPU memory test")
    ap.add_argument("--deep-tools", action="store_true")
    ap.add_argument("--bench", action="store_true")
    ap.add_argument("--bios-dump", metavar="FILE")
    ap.add_argument("--unsafe-firmware-audit", action="store_true", help="chipsec; can hang the machine")
    ap.add_argument("--merge-manual", action="store_true")
    ap.add_argument("--finalize", action="store_true", help="sign report + PDF")
    ap.add_argument("--erase", metavar="/dev/sdX")
    ap.add_argument("--fake-check", metavar="/dev/sdX")
    ap.add_argument("--compare", help="old Raw_Data.json")
    ap.add_argument("--verify", nargs=2, metavar=("FILE", "PUBLIC_KEY"))
    a = ap.parse_args(argv)
    if a.verify:
        ok = verify(*a.verify)
        print("ASLI (signature theek)" if ok else "SHAK: signature match nahi hui")
        return 0 if ok else 1
    if a.erase:
        return more.erase(a.erase)
    if a.fake_check:
        return pro.fake_check(a.fake_check)
    if not a.folder:
        ap.error("report folder dein")
    if a.merge_manual:
        print("Final: %s" % merge_manual(a.folder)["verdict_text"])
        return 0
    if a.finalize:
        print("Signature: %s" % ("lag gayi" if sign(a.folder, os.path.join(HERE, "keys")) else "nahi lag saki"))
        return 0
    rows = nic_checks() + [firmware_check()]
    rows += more.ports() + more.security()
    if a.net_peer:
        rows.append(more.iperf(a.net_peer))
    rep = {}
    if os.path.exists(os.path.join(a.folder, "report.json")):
        with open(os.path.join(a.folder, "report.json"), encoding="utf-8") as fh:
            rep = json.load(fh)
    rows += [batch2.audio_row(rep.get("findings", []), rep.get("meta", {}).get("mode")), batch2.loopback_row(),
             batch2.password_row(batch2.bios_passwords()), batch2.mdm_row() if a.lock_check else ("Company MDM", "na", "--lock-check nahi chalaya"),
             batch2.computrace_row(pro.cmd(pro.sudo(["dmidecode", "-t", "11"]))[1], a.computrace or firmware.computrace_auto()),
             firmware.slot_row(pro.cmd(pro.sudo(["dmidecode", "-t", "slot"]))[1])]
    win_rows, history, install = winforensics.scan()
    raw = audit_raw(a.folder)
    hours = batch1.hardware(raw)["storage"]["hours"]
    unsafe = (audit.parse_all(raw).get("ssd") or {}).get("unsafe") if raw else None
    win_rows = [winforensics.annotate(r, raw.get("os_minidumps"), unsafe) if r[0] == "Windows Black Box" else r
                for r in win_rows]
    rows += hardware_notes(raw)
    rows += win_rows + [reinstall.row(install, hours)]
    if a.vkmark:
        rows.append(batch2.vkmark_result(*pro.cmd(["vkmark"], 900)))
    if a.gpu_burn:
        rows.append(batch2.gpu_burn())
    if a.adb:
        rows.append(batch2.adb_row())
    rows += deep.psu_rows(pro.cmd(["sensors"])[1], rep.get("meta", {}).get("mode"))
    if a.vram:
        rows.append(deep.vram_test())
    if a.deep_tools:
        rows += toolbox.deep_tools(a.folder)
    if a.bench:
        rows.append(toolbox.bench(a.folder))
    if a.bios_dump:
        rows += toolbox.bios_inspect(a.folder, a.bios_dump)
    if a.unsafe_firmware_audit:
        rows.append(toolbox.chipsec(a.folder))
    if a.ram_deep:
        rows.append(ram_deep())
    if a.soak:
        rows.append(pro.soak(max(1, min(a.soak, 60))))
        batch2.save_soak(pro.SAMPLES, a.folder)
    if a.gpu:
        rows.append(pro.gpu())
    if a.lock_check:
        rows.append(pro.lock_check())
    if a.compare:
        try:
            with open(a.compare, encoding="utf-8") as o, open(os.path.join(a.folder, "Raw_Data.json"), encoding="utf-8") as n:
                rows += compare(json.load(o), json.load(n))
        except (OSError, ValueError):
            rows.append(("Purani report se muqabla", "na", "file parhi nahi ja saki"))
    text = "# Izafi checks (score me shamil nahi)\n\n" + "".join("- [%s] %s: %s\n" % (s.upper(), n, d) for n, s, d in rows)
    with open(os.path.join(a.folder, "Extras.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    print(text)
    if os.path.exists(os.path.join(a.folder, "report.json")):
        if a.compare:
            try:
                with open(a.compare, encoding="utf-8") as o, open(os.path.join(a.folder, "Raw_Data.json"), encoding="utf-8") as n:
                    swapped = batch1.diff_hardware(json.load(o), json.load(n))
                if swapped:
                    rows.append(("Purza swap", "warn", ", ".join(swapped)))
            except (OSError, ValueError):
                pass
        now = batch2.disks()
        if a.compare:
            try:
                with open(os.path.join(os.path.dirname(a.compare), "report.json"), encoding="utf-8") as fh:
                    grew = winforensics.worse(json.load(fh)["extras"]["windows_history"], history)
                if grew:
                    rows.append(("Naye Windows errors", "warn", ", ".join(grew)))
            except (OSError, ValueError, KeyError):
                pass
        if a.compare:
            try:
                with open(os.path.join(os.path.dirname(a.compare), "report.json"), encoding="utf-8") as fh:
                    before = json.load(fh)["extras"]["disks"]
                changes = batch2.disk_changes(before, now)
                if changes:
                    rows.append(("Storage badlao", "warn", ", ".join(changes)))
            except (OSError, ValueError, KeyError):
                pass
        x = batch1.apply(a.folder, rows, os.path.join(HERE, "keys"))
        path = os.path.join(a.folder, "report.json")
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        data["extras"].update(windows_history=history, disks=now, urdu=batch2.ADVICE_UR[x["risk"]] if a.urdu else None)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        with open(os.path.join(a.folder, "passport.json"), encoding="utf-8") as fh:
            passport = json.load(fh)
        passport["hardware"]["disks"] = now
        passport["windows_history"] = history
        with open(os.path.join(a.folder, "passport.json"), "w", encoding="utf-8") as fh:
            json.dump(passport, fh, ensure_ascii=False, indent=1)
        data["extras"]["investigator"] = deep.investigate(data)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        batch2.fleet(os.path.dirname(os.path.abspath(a.folder)))
        if a.sync_url:
            print("Sync: %s" % batch2.sync(a.sync_url, os.path.join(a.folder, "passport.json")))
        print("Risk %s: %s" % (x["risk"], x["advice"]))
        pro.dashboard(os.path.dirname(os.path.abspath(a.folder)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
