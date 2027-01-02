#!/usr/bin/env python3
"""Opt-in wrappers around external tools. A missing tool gives an 'na' row, never an error."""
import glob, json, os, re, shutil, tarfile, tempfile, time

import batch2
import offline_db
import parsers
import safeio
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
    safeio.write(os.path.join(folder, name), text)


def nvme_status(results):
    """results = {command: text} for one drive -> (status, detail)."""
    smart = parsers.smart_log(results.get("smart-log"))
    errors, test = parsers.error_log(results.get("error-log")), parsers.self_test(results.get("self-test-log"))
    ident = parsers.id_ctrl(results.get("id-ctrl")) or {}
    if not smart:
        return "na", "smart-log parha nahi ja saka"
    bad = smart["critical_warning"] or smart["media_errors"] or (test or {}).get("failed")
    warn = smart["percent_used"] >= 90      # old log entries with no media errors are only listed
    logged, benign = error_summary(results)
    errors = logged if logged is not None else errors
    warn = warn or (errors or 0) > 1000 and not benign
    detail = "%s fw %s: media %d, error log %s, self-test fail %s, used %d%%" % (
        ident.get("model", "?"), ident.get("firmware", "?"), smart["media_errors"],
        "?" if errors is None else errors, (test or {}).get("failed", "?"), smart["percent_used"])
    if (errors or 0) > 1000:
        detail += (" | INFO: sab darj entries 'Invalid Field in Command' hain (driver ka command, media error nahi)"
                   if benign else " | ATTENTION: error log 1000 se zyada")
    return ("bad" if bad else "warn" if warn else "ok"), detail


def error_summary(results):
    """(total error log entries from SMART, True if every recorded entry is status code 0x02)."""
    try:
        total = json.loads(results.get("smart-log") or "{}").get("num_err_log_entries")
        entries = json.loads(results.get("error-log") or "{}").get("errors") or []
    except (ValueError, AttributeError):
        return None, False
    used = [e for e in entries if e.get("error_count")]
    return total, bool(used) and all(int(e.get("status_field", 0)) & 0x7ff == 0x02 for e in used)


def nvme_dump(folder):
    rows, raw = [], {}
    for dev in sorted(glob.glob("/dev/nvme?")):
        results = {}
        for sub in ("smart-log", "error-log", "id-ctrl", "self-test-log"):
            code, text = pro.cmd(pro.sudo(["nvme", sub, dev, "-o", "json"]))
            if code == 0:
                results[sub] = text
        raw[dev] = results
        rows.append(("NVMe " + os.path.basename(dev),) + nvme_status(results))
    if not rows:
        return [("NVMe deep", "na", "NVMe drive nahi")]
    save(folder, "nvme_deep.json", json.dumps(raw))
    return rows


def capture(folder, name, args, outfile, judge, timeout=300):
    """Run, keep the raw text, and turn it into a row. judge(text) -> (status, detail) or None."""
    code, text = pro.cmd(args, timeout)
    if code is None:
        return (name, "na", "tool nahi mila ya waqt khatam")
    verdict = judge(text)
    if outfile == "intel_gpu.json":
        text = json_array(text)
    save(folder, outfile, text if text.strip() else "EMPTY: exit code %s, stdout/stderr khali (%s)\n" % (code, " ".join(args)))
    if verdict:
        return (name,) + verdict
    why = "khali output" if not text.strip() else text.strip().splitlines()[0][:90]
    return (name, "na", "%s: exit code %s: %s" % (outfile, code, why))


def json_array(text):
    """timeout kills intel_gpu_top before it prints the closing bracket: keep only whole objects."""
    decoder, pos, objs = json.JSONDecoder(), 0, []
    while True:
        pos = (text or "").find("{", pos)
        if pos < 0:
            break
        try:
            obj, pos = decoder.raw_decode(text, pos)
        except ValueError:
            break
        objs.append(obj)
    return json.dumps(objs, indent=1) if objs else text


def j_fwupd(t):
    d = parsers.fwupd(t)
    if not d:
        return d
    live = [f for f in d["failed"] if "linux" in f.lower()]
    absent = [f for f in d["failed"] if f in d.get("unsupported", [])]
    real = [f for f in d["failed"] if f not in live and f not in absent]
    text = "HSI:%s, %d/%d check fail" % ("?" if d["hsi"] is None else d["hsi"], len(d["failed"]), d["total"])
    for label, names in (("laptop firmware", real), ("live USB ki wajah se", live), ("hardware me feature nahi", absent)):
        if names:
            text += " | %s: %s" % (label, ", ".join(names))
    return ("warn" if real or d["hsi"] == 0 else "ok", text)


def j_edid(t, lookup=offline_db.lookup_edid):
    d = parsers.edid(t)
    if not d:
        return None
    known = lookup(d["pnp"], d["code"])
    return ("ok" if d["checksum_ok"] else "warn", "%s %04X, %s, %s, checksum %s%s" % (
        d["pnp"], d["code"], d["year"], d["resolution"], "theek" if d["checksum_ok"] else "KHARAB",
        ", database: %s inch %s" % (known["inch"], known["res"]) if known else ", database me nahi"))


def j_gpu(t):
    d = parsers.intel_gpu_top(t)
    return d and ("ok", "IDLE / NO_LOAD (load test nahi): %d samples, max busy %.0f%%" % (d["samples"], d["max_busy"]) + (", max %.0f MHz" % d["max_mhz"] if d["max_mhz"] >= 50 else ", MHz reading ghalat/namumkin (ignore)"))


def j_lact(t):
    d = parsers.lact(t)
    return d and ("ok", "; ".join("%s: %s" % kv for kv in list(d.items())[:5]))


def j_hwprobe(t):
    d = parsers.hwprobe(t)
    return d and ("warn" if d["failed"] else "ok", "%d devices, fail: %s" % (d["devices"], ", ".join(d["failed"][:4]) or "koi nahi"))


def edid_dump(folder):
    paths = []
    for p in sorted(glob.glob("/sys/class/drm/*/edid")):
        with open(p, "rb") as fh:
            if fh.read(1):            # disconnected connectors have an empty EDID
                paths.append(p)
    rows = [capture(folder, "EDID decode", ["edid-decode", p], "edid%s.txt" % ("" if i == 0 else i), j_edid)
            for i, p in enumerate(paths)]
    good = [r for r in rows if r[1] != "na"]
    return good[0] if good else ("EDID decode", "na", "edid-decode ya screen data nahi")


def intel_gpu(folder):
    # intel_gpu_top runs until stopped, so timeout ends it and its output is still read
    return capture(folder, "Intel GPU (intel_gpu_top)",
                   pro.sudo(["timeout", "5", "intel_gpu_top", "-J", "-s", "1000"]), "intel_gpu.json", j_gpu, 20)


def hw_probe(folder):
    """-save only: nothing is uploaded."""
    if not shutil.which("hw-probe"):
        return ("hw-probe (offline)", "na", "tool nahi mila")
    out = os.path.join(folder, "hw_probe")
    os.makedirs(out, exist_ok=True)          # hw-probe refuses a missing folder
    code, _ = pro.cmd(pro.sudo(["hw-probe", "-all", "-save", out]), 600)
    archive = os.path.join(out, "hw.info.txz")
    if code != 0 or not os.path.exists(archive):
        return ("hw-probe (offline)", "na", "snapshot nahi bana")
    try:
        with tarfile.open(archive) as tar:
            text = tar.extractfile("hw.info/devices").read().decode("utf-8", "replace")
    except (OSError, KeyError, tarfile.TarError, AttributeError):
        return ("hw-probe (offline)", "na", "archive parhi nahi gayi")
    verdict = j_hwprobe(text)
    return ("hw-probe (offline)",) + verdict if verdict else ("hw-probe (offline)", "na", "devices list khali")


def deep_tools(folder):
    rows = nvme_dump(folder) + [edid_dump(folder),
                                capture(folder, "fwupd security", ["fwupdmgr", "security", "--json"], "fwupd.json", j_fwupd),
                                thermal_timeline(folder), intel_gpu(folder)]
    if have("lact"):
        pro.cmd(pro.sudo(["systemctl", "start", "lactd"]))
    rows += [capture(folder, "LACT GPU info", ["lact", "cli", "info"], "lact.txt", j_lact, 60), hw_probe(folder)]
    return rows


def thermal_timeline(folder, count=15, gap=2.0):
    """Timed s-tui samples -> soak.csv, soak.png and a throttle summary."""
    samples, start = [], time.time()
    for i in range(count):
        d = parsers.stui(pro.cmd(["s-tui", "-j"], 20)[1])
        if not d:
            break
        samples.append((int(time.time() - start), d["temp"], round(d["ghz"], 2)))
        if i + 1 < count:
            time.sleep(gap)
    s = parsers.thermal_summary(samples)
    if not s or not s["max_temp"]:       # a clock without a temperature proves nothing
        return ("Thermal timeline", "na", "s-tui nahi mila ya sensor data nahi")
    if not os.path.exists(os.path.join(folder, "soak.csv")):
        batch2.save_soak(samples, folder, "IDLE / NO_LOAD (%d sec): yeh stress test ka saboot NAHI" % samples[-1][0] if samples else "")
        open(os.path.join(folder, "soak_idle"), "w").close()
    return ("Thermal timeline", "warn" if s["throttled_samples"] else "ok", "IDLE / NO_LOAD (stress proof nahi): max %.0f C, %.2f-%.2f GHz, throttle samples %d" % (
        s["max_temp"], s["min_ghz"], s["max_ghz"], s["throttled_samples"]))


def bench(folder, test="pts/compress-7zip"):
    """Offline only: the test must already be installed, nothing is downloaded during an audit."""
    home = os.path.expanduser("~/.phoronix-test-suite")
    if not glob.glob(os.path.join(home, "installed-tests", test + "-*")):
        return ("Phoronix benchmark", "na", "test pehle se install nahi: phoronix-test-suite install " + test)
    os.environ.update(TEST_RESULTS_NAME="audit", TEST_RESULTS_IDENTIFIER="audit", FORCE_TIMES_TO_RUN="1")
    pro.cmd(["phoronix-test-suite", "batch-benchmark", test], 1800)
    found = sorted(glob.glob(os.path.join(home, "test-results", "audit*", "composite.xml")), key=os.path.getmtime)
    if not found:
        return ("Phoronix benchmark", "na", "nateeja file nahi bani")
    shutil.copy(found[-1], os.path.join(folder, "benchmark.xml"))
    with open(found[-1], encoding="utf-8") as fh:
        results = parsers.pts(fh.read())
    if not results:
        return ("Phoronix benchmark", "na", "XML parha nahi gaya")
    return ("Phoronix benchmark", "ok", "; ".join("%s %.0f %s" % r for r in results[:3]))


def dump_problem(path):
    """Why a supplied BIOS dump must not be inspected, or None."""
    real = os.path.realpath(path)
    if real.startswith(("/dev/", "/sys/", "/proc/")) or not os.path.isfile(real):
        return "aam file dein (device nahi)"
    if not 512 * 1024 <= os.path.getsize(real) <= 64 * 1024 * 1024:
        return "size BIOS dump jaisa nahi (0.5-64 MB)"
    return None


def bios_inspect(folder, dump):
    """Works on a copy of a BIOS dump the person supplied. Never touches the flash chip."""
    why = dump_problem(dump)
    if why:
        return [("BIOS dump", "na", why)]
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        copy = shutil.copy(dump, os.path.join(tmp, "bios.bin"))
        code, text = pro.cmd([have("uefiextract") or "uefiextract", copy, "report"], 600)
        report = copy + ".report.txt"
        if code == 0 and os.path.exists(report):
            with open(report, errors="replace") as fh:
                text = fh.read()
            save(folder, "uefi_report.txt", text)
        d = parsers.uefi_report(text) if code == 0 else None
        rows.append(("BIOS UEFIExtract", "ok", "volumes %(volumes)d, files %(files)d, GUID %(guids)d, ME region %(intel_me)s, signed %(signed_sections)d" % d)
                    if d else ("BIOS UEFIExtract", "na", "image parse nahi hui"))
        # "$FPT" marks an Intel ME firmware partition table
        code, text = pro.cmd([have("uefifind") or "uefifind", copy, "all", "count", "24465054"], 600)
        hit = ["0"] if code == 8 and not text.strip() else text.strip().split()     # exit 8 = no match
        code = 0 if code == 8 and hit == ["0"] else code
        rows.append(("BIOS UEFIFind", "ok", "Intel ME table ($FPT) matches: " + hit[-1]) if code == 0 and hit and hit[-1].isdigit()
                    else ("BIOS UEFIFind", "na", "pattern nahi mila ya tool nahi"))
        rows.append(capture(folder, "BIOS Binwalk", ["binwalk", copy], "binwalk.txt",
                            lambda t: ("ok", "%d signatures (binwalk.txt)" % n) if (n := len(re.findall(r"^\d+\s+0x", t, re.M))) else None, 600))
    return rows


def chipsec(folder, ask=input):
    print("\n*** KHATRA: chipsec firmware ko low-level chherta hai. Laptop HANG ya REBOOT ho sakta hai. ***")
    if ask("Apni machine hai aur data save hai to likhein I ACCEPT: ").strip() != "I ACCEPT":
        return ("chipsec", "na", "cancel")
    python = os.path.join(TOOLS, "chipsec-venv", "bin", "chipsec_main")
    exe = python if os.path.exists(python) else "chipsec_main"
    return capture(folder, "chipsec", pro.sudo([exe]), "chipsec.txt", j_chipsec, 900)


def j_chipsec(t):
    d = parsers.chipsec(t)
    return d and ("bad" if d["FAILED"] else "warn" if d["WARNING"] else "ok",
                  "passed %d, failed %d, warning %d" % (len(d["PASSED"]), len(d["FAILED"]), len(d["WARNING"])))
