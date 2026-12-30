#!/usr/bin/env python3
"""Opt-in wrappers around external tools. A missing tool gives an 'na' row, never an error."""
import glob, json, os, shutil, tempfile

import pro

TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools")


def have(name):
    local = os.path.join(TOOLS, name)
    return local if os.path.exists(local) else shutil.which(name)


def row(name, code, text, ok="data liya"):
    if code is None:
        return (name, "na", "tool nahi mila ya waqt khatam")
    return (name, "ok" if code == 0 else "na", ok if code == 0 else "tool chala magar data nahi: " + text.strip()[:80])


def save(folder, name, text):
    with open(os.path.join(folder, name), "w", encoding="utf-8") as fh:
        fh.write(text)


def nvme_dump(folder):
    out, bad = {}, 0
    for dev in sorted(glob.glob("/dev/nvme?")):
        for log in ("smart-log", "error-log"):
            code, text = pro.cmd(pro.sudo(["nvme", log, dev, "-o", "json"]))
            if code == 0:
                out[os.path.basename(dev) + " " + log] = text
                bad += media_errors(text)
    if not out:
        return ("NVMe deep", "na", "NVMe nahi ya nvme-cli nahi")
    save(folder, "nvme_deep.json", json.dumps(out))
    return ("NVMe deep", "bad" if bad else "ok", "media errors: %d (nvme_deep.json)" % bad)


def media_errors(text):
    try:
        return int(json.loads(text).get("media_errors", 0))
    except (ValueError, AttributeError, TypeError):
        return 0


def simple(folder, name, args, outfile, timeout=300):
    code, text = pro.cmd(args, timeout)
    if code == 0:
        save(folder, outfile, text)
    return row(name, code, text, outfile)


def edid_dump(folder):
    out = []
    for path in glob.glob("/sys/class/drm/*/edid"):
        code, text = pro.cmd(["edid-decode", path])
        if text.strip() and code is not None:
            out.append(text)
    if not out:
        return ("EDID decode", "na", "edid-decode ya screen data nahi")
    save(folder, "edid.txt", "\n".join(out))
    return ("EDID decode", "ok", "edid.txt")


def deep_tools(folder):
    rows = [nvme_dump(folder), edid_dump(folder),
            simple(folder, "fwupd security", ["fwupdmgr", "security", "--force"], "fwupd_security.txt"),
            simple(folder, "s-tui snapshot", ["s-tui", "-j"], "stui.json", 60),
            simple(folder, "Intel GPU (igt)", ["lsgpu"], "lsgpu.txt", 60)]
    if have("lact"):
        pro.cmd(pro.sudo(["systemctl", "start", "lactd"]))
    rows.append(simple(folder, "LACT GPU info", ["lact", "cli", "info"], "lact.txt", 60))
    if shutil.which("hw-probe"):      # -save keeps it local; nothing is uploaded
        out = os.path.join(folder, "hw_probe")
        rows.append(row("hw-probe (offline)", *pro.cmd(pro.sudo(["hw-probe", "-all", "-save", out]), 600), ok="hw_probe/"))
    else:
        rows.append(("hw-probe (offline)", "na", "tool nahi mila"))
    return rows


def bench(folder, test="pts/compress-7zip"):
    return simple(folder, "Phoronix benchmark", ["phoronix-test-suite", "batch-benchmark", test], "benchmark.txt", 1800)


def bios_inspect(folder, dump):
    """Inspects a copy of a BIOS dump the person supplied. Nothing is read from or written to the chip."""
    if not os.path.isfile(dump):
        return [("BIOS dump", "na", "file nahi mili")]
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        copy = shutil.copy(dump, os.path.join(tmp, "bios.bin"))
        for name, args, out in (("UEFIExtract", [have("uefiextract") or "uefiextract", copy, "report"], "uefi_report.txt"),
                                ("Binwalk", ["binwalk", copy], "binwalk.txt")):
            code, text = pro.cmd(args, 600)
            report = copy + ".report.txt"
            if name == "UEFIExtract" and os.path.exists(report):
                with open(report, errors="replace") as fh:
                    text += fh.read()
            if code == 0 and "may be corrupted" in text:
                code = 1
            if code == 0:
                save(folder, out, text)
            rows.append(row("BIOS " + name, code, text, out))
    return rows


def chipsec(folder, ask=input):
    print("\n*** KHATRA: chipsec firmware ko low-level chherta hai. Laptop HANG ya REBOOT ho sakta hai. ***")
    if ask("Apni machine hai aur data save hai to likhein I ACCEPT: ").strip() != "I ACCEPT":
        return ("chipsec", "na", "cancel")
    return simple(folder, "chipsec", pro.sudo(["chipsec_main"]), "chipsec.txt", 900)
