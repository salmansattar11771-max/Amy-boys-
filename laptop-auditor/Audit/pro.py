#!/usr/bin/env python3
"""Opt-in soak / GPU / lock / fake-storage checks, plus buyer passport and shop dashboard."""
import csv, glob, hashlib, html, json, os, re, shutil, subprocess, tempfile, time


def cmd(args, timeout=60):
    if not shutil.which(args[0]):
        return None, ""
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, errors="replace")
        return r.returncode, r.stdout + r.stderr
    except (OSError, subprocess.TimeoutExpired):
        return None, ""


def sudo(args):
    return args if os.geteuid() == 0 else ["sudo", "-n"] + args


def max_temp():
    temps = [0]
    for path in glob.glob("/sys/class/thermal/thermal_zone*/temp"):
        try:
            with open(path) as fh:
                temps.append(int(fh.read()) / 1000)
        except (OSError, ValueError):
            pass
    return max(temps)


def soak_grade(code, peak):
    if code is None:
        return "na"
    if code != 0:
        return "bad"
    return "warn" if peak >= 95 else "ok"


SAMPLES = []


def soak(minutes):
    if not shutil.which("stress-ng"):
        return ("Soak test", "na", "stress-ng nahi mila")
    proc = subprocess.Popen(["stress-ng", "--cpu", "0", "--vm", "1", "--vm-bytes", "25%", "--verify",
                             "--timeout", "%dm" % minutes], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    peak, end = 0, time.time() + minutes * 60 + 120
    while proc.poll() is None and time.time() < end:
        peak = max(peak, max_temp())
        import batch2
        SAMPLES.append((int(time.time() - (end - minutes * 60 - 120)), max_temp(), round(batch2.cur_ghz(), 2)))
        time.sleep(5)
    if proc.poll() is None:
        proc.kill()
        return ("Soak test", "bad", "test waqt par khatam nahi hua")
    return ("Soak test", soak_grade(proc.returncode, peak), "%d min, max %.0f C, exit %d" % (minutes, peak, proc.returncode))


def gpu_result(code, text):
    renderer = re.search(r"GL_RENDERER:\s*(.+)", text)
    score = re.search(r"glmark2 Score:\s*(\d+)", text)
    if not score or not renderer or "llvmpipe" in renderer.group(1).lower():
        return ("GPU test", "na", "asli GPU par test nahi hua")
    return ("GPU test", "ok" if code == 0 else "warn", "%s, score %s" % (renderer.group(1).strip(), score.group(1)))


def gpu():
    return gpu_result(*cmd(["glmark2"], 900))


def lock_check():
    """Mounts Windows partitions read-only and looks for an Autopilot profile."""
    code, text = cmd(["lsblk", "-rno", "PATH,FSTYPE"])
    parts = [l.split()[0] for l in text.splitlines() if l.endswith(" ntfs")]
    looked = 0
    for part in parts:
        point = tempfile.mkdtemp()
        if cmd(sudo(["mount", "-o", "ro", part, point]))[0] != 0:
            continue
        looked += 1
        found = os.path.exists(os.path.join(point, "Windows/Provisioning/Autopilot/AutopilotConfigurationFile.json"))
        cmd(sudo(["umount", point]))
        if found:
            return ("Company lock (Autopilot)", "warn", "shak: Autopilot profile mili, seller se release karwayein")
    detail = "nishani nahi mili" if looked else "Windows partition parh nahi saka"
    return ("Company lock (Autopilot)", "na", detail + "; online Windows setup se confirm karein")


def disk_blocked(info):
    """info = one lsblk -J device. Anything mounted or labelled Ventoy is off limits."""
    nodes = [info] + (info.get("children") or [])
    return info.get("type") != "disk" or any(
        n.get("mountpoint") or "ventoy" in (n.get("label") or "").lower() or n.get("label") == "VTOYEFI" for n in nodes)


def fake_check(dev):
    code, text = cmd(["lsblk", "-J", "-o", "PATH,TYPE,SERIAL,MODEL,SIZE,LABEL,MOUNTPOINT", dev])
    if code != 0 or not shutil.which("f3probe"):
        print("Skip: device ya f3probe nahi mila (sudo apt install f3)")
        return 1
    info = json.loads(text)["blockdevices"][0]
    if disk_blocked(info) or not info.get("serial"):
        print("BLOCKED: yeh boot/mounted disk hai ya serial nahi mila")
        return 1
    print("%s  %s  serial %s\nPehle data backup karein." % (info.get("model"), info.get("size"), info["serial"]))
    if input("Test ke liye serial dobara likhein: ").strip() != info["serial"]:
        print("Cancel")
        return 1
    return subprocess.call(sudo(["f3probe", "--time-ops", dev]))


def passport(folder):
    path = os.path.join(folder, "report.json")
    with open(path, "rb") as fh:
        blob = fh.read()
    data = json.loads(blob)
    meta = data.get("meta", {})
    out = {k: meta.get(k) for k in ("date", "mode", "manufacturer", "model", "serial")}
    out.update(score=data.get("score"), verdict=data.get("verdict"), report_sha256=hashlib.sha256(blob).hexdigest())
    with open(os.path.join(folder, "passport.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    try:
        import qrcode
        qrcode.make(json.dumps(out)).save(os.path.join(folder, "Passport_QR.png"))
    except ImportError:
        pass
    return out


def dashboard(root):
    history = os.path.join(root, "history.csv")
    if not os.path.exists(history):
        return False
    with open(history, encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    def cells(r, head=False):
        r = r + [""] * (13 - len(r))
        warn = "Warn" if head else {"NEG": "Warn", "NO": "Fail", "NA": "Warn"}.get(r[6]) or (
            "Warn" if r[9] in ("Medium", "High") or r[10] not in ("", "COMPLETE") else "")
        tag = "th" if head else "td"
        return "".join("<%s>%s</%s>" % (tag, html.escape(c), tag) for c in r[:7] + [warn, r[8], r[10]])
    body = "".join("<tr>%s</tr>" % cells(r) for r in rows[1:])
    head = cells(rows[0][:8] + ["coverage_pct", "risk", "manual_status"], True) if rows else ""
    page = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Shop reports</title>"
            "<style>body{font-family:sans-serif}td,th{border:1px solid #999;padding:4px}table{border-collapse:collapse}</style>"
            "<input placeholder='serial / model search' oninput=\"for(const r of document.querySelectorAll('tbody tr'))"
            "r.hidden=!r.textContent.toLowerCase().includes(this.value.toLowerCase())\">"
            "<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table>" % (head, body))
    page += ("<p><button onclick=\"const t=[...document.querySelectorAll('tr:not([hidden])')].map(r=>[...r.cells]"
             ".map(c=>JSON.stringify(c.textContent)).join()).join('\\n');const a=document.createElement('a');"
             "a.href='data:text/csv,'+encodeURIComponent(t);a.download='reports.csv';a.click()\">CSV export</button>")
    with open(os.path.join(root, "dashboard.html"), "w", encoding="utf-8") as fh:
        fh.write(page)
    return True
