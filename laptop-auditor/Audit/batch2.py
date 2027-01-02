#!/usr/bin/env python3
"""Storage list, audio/loopback, soak graph, GPU tools, wipe proof, firmware and company-lock parsers."""
import csv
import io
import safeio, glob, json, os, re, shutil, subprocess, tempfile, time, urllib.request

import pro

ADVICE_UR = {"High": "نہ خریدیں", "Medium": "قیمت کم کروائیں", "Low": "خرید سکتے ہیں"}
STANDARD = "workflow-aligned with NIST SP 800-88 Rev. 2 / IEEE 2883-2022"


def parse_disks(text):
    try:
        devs = json.loads(text)["blockdevices"]
    except (ValueError, KeyError):
        return []
    return [{k: d.get(k) for k in ("name", "model", "serial", "size", "tran")}
            for d in devs if d.get("type") == "disk" and d.get("tran") != "usb" and not d["name"].startswith(("zram", "loop"))]


def disks():
    return parse_disks(pro.cmd(["lsblk", "-J", "-d", "-o", "NAME,TYPE,MODEL,SERIAL,SIZE,TRAN"])[1])


def disk_changes(old, new):
    a, b = ({(d.get("serial"), d.get("model")) for d in x} for x in (old, new))
    return ["removed %s" % m for _, m in a - b] + ["added %s" % m for _, m in b - a]


def audio_row(findings, mode):
    f = next((x for x in findings if x.get("key") == "avtest"), None)
    if not f:
        return ("Audio I/O", "na", "audio test nahi chala" + (" (desktop)" if mode == "desktop" else ""))
    status = "na" if mode == "desktop" and f["status"] == "warn" else f["status"]
    return ("Audio I/O", status, f["detail"])


def plug_present(amixer):
    on = re.findall(r"name='(Headphone|Mic) Jack'\s*\n[^\n]*\n\s*: values=on", amixer)
    return {"Headphone", "Mic"} <= set(on)


def loopback_row():
    found = plug_present(pro.cmd(["amixer", "-c", "0", "contents"])[1])
    return ("Loopback plug", "ok" if found else "na", "headphone + mic jack lage hain" if found else "no loopback plug")


def graph(samples, path, title=""):
    """samples = [(seconds, temp_c, ghz)] -> PNG with temperature (red) and GHz (blue)."""
    from PIL import Image, ImageDraw
    if len(samples) < 2:
        return False
    im = Image.new("RGB", (900, 360), "white")
    d = ImageDraw.Draw(im)
    end = samples[-1][0] or 1
    for col, color, label in ((1, "red", "Temp C"), (2, "blue", "CPU GHz")):
        top = max(s[col] for s in samples) or 1
        d.line([(40 + 820 * s[0] / end, 320 - 260 * s[col] / top) for s in samples], fill=color, width=3)
        d.text((40 + (col - 1) * 260, 15), "%s (max %.1f)" % (label, top), fill=color)
    d.line([(40, 40), (40, 320), (860, 320)], fill="black")
    if title:
        d.text((40, 340), title, fill="black")
    d.text((800, 335), "%d sec" % end, fill="black")
    im.save(path)
    return True


def cur_ghz():
    vals = []
    for p in glob.glob("/sys/devices/system/cpu/cpu*/cpufreq/scaling_cur_freq"):
        try:
            with open(p) as fh:
                vals.append(int(fh.read()) / 1e6)
        except (OSError, ValueError):
            pass
    return sum(vals) / len(vals) if vals else 0.0


def save_soak(samples, folder, title=""):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["sec", "temp_c", "ghz"])
    w.writerows(samples)
    safeio.write(os.path.join(folder, "soak.csv"), buf.getvalue())
    graph(samples, os.path.join(folder, "soak.png"), title)


def vkmark_result(code, text):
    dev, score = re.search(r"Device Name:\s*(.+)", text), re.search(r"vkmark Score:\s*(\d+)", text)
    if not dev or not score or re.search(r"llvmpipe|lavapipe", dev.group(1), re.I):
        return ("Vulkan test", "na", "asli GPU par test nahi hua")
    return ("Vulkan test", "ok" if code == 0 else "warn", "%s, score %s" % (dev.group(1).strip(), score.group(1)))


def gpuburn_result(text, overheated):
    if overheated:
        return ("GPU burn", "bad", "temperature limit par roka gaya")
    if "FAULTY" in text:
        return ("GPU burn", "bad", "GPU errors mile")
    return ("GPU burn", "ok", "errors nahi") if re.search(r"GPU \d+.*OK", text) else ("GPU burn", "na", "test nahi hua")


def gpu_burn(seconds=60, limit=90):
    if not shutil.which("gpu_burn") or not shutil.which("nvidia-smi"):
        return ("GPU burn", "na", "NVIDIA / gpu-burn nahi mila")
    hot = False
    with tempfile.TemporaryFile("w+") as log:
        proc = subprocess.Popen(["gpu_burn", "-m", "50%", "-t", str(seconds)], stdout=log, stderr=log)
        end = time.time() + seconds + 60
        while proc.poll() is None:
            temps = pro.cmd(["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader"])[1].split()
            hot = any(t.isdigit() and int(t) >= limit for t in temps)
            if hot or time.time() > end:
                proc.kill()
                proc.wait()
                break
            time.sleep(2)
        log.seek(0)
        return gpuburn_result(log.read(), hot)


def parse_hpa(n_text, dco_text=""):
    m = re.search(r"max sectors\s*=\s*(\d+)/(\d+)", n_text)
    real = re.search(r"Real max sectors:\s*(\d+)", dco_text)
    hpa = None if not m else int(m.group(1)) < int(m.group(2))
    dco = None if not (m and real) else int(m.group(2)) < int(real.group(1))
    return {"hpa": hpa, "dco": dco}


def readback(path, samples=64, block=1 << 20):
    """Sampled check that the device reads back as zeros. Not a full-surface verification."""
    try:
        with open(path, "rb", buffering=0) as fh:
            size = fh.seek(0, os.SEEK_END)
            if size <= 0:
                return False
            step = max((size - block) // max(samples - 1, 1), 0)
            for i in range(samples):
                fh.seek(min(i * step, max(size - block, 0)))
                if any(fh.read(block)):
                    return False
        return True
    except OSError:
        return False


def certificate(cert, folder):
    from fpdf import FPDF
    cert = dict(cert, standard=STANDARD)
    name = "Sanitization_%s" % re.sub(r"\W", "_", cert.get("serial", "unknown"))
    with open(os.path.join(folder, name + ".json"), "w") as fh:
        json.dump(cert, fh, indent=1)
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, "Certificate of Sanitization", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    for k, v in cert.items():
        text = "%s: %s" % (k, v)
        pdf.multi_cell(0, 6, text.encode("latin-1", "replace").decode("latin-1"), new_x="LMARGIN", new_y="NEXT")
    pdf.output(os.path.join(folder, name + ".pdf"))
    return os.path.join(folder, name + ".pdf")


def bios_passwords(root="/sys/class/firmware-attributes"):
    out = {}
    for p in glob.glob(os.path.join(root, "*", "authentication", "*", "is_enabled")):
        with open(p) as fh:
            out[os.path.basename(os.path.dirname(p))] = fh.read().strip() == "1"
    return out


def password_row(found):
    on = [k for k, v in found.items() if v]
    if on:
        return ("BIOS password", "warn", "laga hua: " + ", ".join(on))
    return ("BIOS password", "ok" if found else "na", "nahi laga" if found else "firmware yeh info nahi deta, BIOS me dekhein")


def computrace_row(oem_strings, answer=None):
    """answer = what the person saw in BIOS: disabled-permanent | disabled | enabled."""
    if answer:
        status = {"disabled-permanent": "ok", "disabled": "warn", "enabled": "bad"}[answer]
        return ("Computrace/Absolute", status, "BIOS halat: " + answer)
    hint = re.search(r"computrace|absolute", oem_strings, re.I)
    return ("Computrace/Absolute", "warn" if hint else "na",
            "BIOS > Security me dekhein (Permanently Disabled / Disabled / Enabled), phir --computrace se batayein")


MDM_PATHS = {"Autopilot profile": "Windows/Provisioning/Autopilot/AutopilotConfigurationFile.json",
             "Intune agent": "ProgramData/Microsoft/IntuneManagementExtension",
             "SCCM client": "Windows/CCM"}


def mdm_indicators(mount):
    """Only looks at system folders; never opens user files."""
    return [name for name, rel in MDM_PATHS.items() if os.path.exists(os.path.join(mount, rel))]


def mdm_row():
    found, looked = [], 0
    for line in pro.cmd(["lsblk", "-rno", "PATH,FSTYPE"])[1].splitlines():
        if not line.endswith(" ntfs"):
            continue
        with tempfile.TemporaryDirectory() as point:
            if pro.cmd(pro.sudo(["mount", "-o", "ro", line.split()[0], point]))[0] != 0:
                continue
            looked += 1
            found += mdm_indicators(point)
            pro.cmd(pro.sudo(["umount", point]))
    if found:
        return ("Company MDM", "warn", "shak: " + ", ".join(sorted(set(found))))
    return ("Company MDM", "na", ("nishani nahi mili" if looked else "Windows parh nahi saka") + "; domain join online confirm karein")


def adb_row():
    code, text = pro.cmd(["adb", "shell", "getprop", "ro.product.model"], 20)
    return ("Android (ADB)", "ok" if code == 0 else "na", text.strip() if code == 0 else "phone / adb nahi mila")


def sync(url, path):
    if not url.startswith(("https://", "http://")):
        return False
    try:
        with open(path, "rb") as fh:
            req = urllib.request.Request(url, data=fh.read(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15):
            return True
    except (OSError, ValueError):
        return False


PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><title>Fleet</title>
<style>body{font-family:sans-serif}td,th{border:1px solid #999;padding:4px}table{border-collapse:collapse;display:block;overflow:auto}</style>
<input id=q placeholder=Search><select id=m><option value="">All<option>laptop<option>desktop</select>
<select id=s><option value="">All<option>Pass<option>Warn<option>Fail<option>Adhura</select><div id=g></div><table id=t></table>
<script>const D=__DATA__,K=["date","mode","model","serial","score","status","soh","temp"];
function draw(){const r=D.filter(x=>(!m.value||x.mode==m.value)&&(!s.value||x.status==s.value)&&JSON.stringify(x).toLowerCase().includes(q.value.toLowerCase()));
t.textContent="";const h=t.insertRow();K.forEach(k=>h.insertCell().textContent=k);
r.forEach(x=>{const row=t.insertRow();K.forEach(k=>row.insertCell().textContent=x[k]??"N/A")});
const bars=(title,v)=>"<p>"+title+'</p><svg width="300" height="80">'+v.slice(-30).map((n,i)=>'<rect x="'+i*10+'" y="'+(80-Math.min(+n||0,100)*.8)+'" width="8" height="'+Math.min(+n||0,100)*.8+'"/>').join("")+"</svg>";
g.innerHTML=bars("Battery SoH %",r.map(x=>x.soh))+bars("Max temp C",r.map(x=>x.temp).filter(v=>v!=null))+"<p>Pass rate: "+(r.length?Math.round(100*r.filter(x=>x.status=="Pass").length/r.length):0)+"%</p>"}
q.oninput=m.onchange=s.onchange=draw;draw()</script>"""


def fleet(root):
    rows = []
    for folder in sorted(glob.glob(os.path.join(root, "*", ""))):
        try:
            with open(os.path.join(folder, "report.json"), encoding="utf-8") as fh:
                rep = json.load(fh)
        except (OSError, ValueError):
            continue
        meta, x = rep.get("meta", {}), rep.get("extras") or {}
        temps = []
        if os.path.exists(os.path.join(folder, "soak.csv")):
            with open(os.path.join(folder, "soak.csv")) as fh:
                temps = [float(r["temp_c"]) for r in csv.DictReader(fh)]
        rows.append({"date": meta.get("date"), "mode": meta.get("mode"), "model": meta.get("model"),
                     "serial": meta.get("serial"), "score": rep.get("score"),
                     "status": "Adhura" if rep.get("manual_complete") is False and rep.get("verdict") == "YES" else
                     {"YES": "Pass", "NEG": "Warn", "NO": "Fail"}.get(rep.get("verdict"),
                     {"Low": "Pass", "High": "Fail"}.get(x.get("risk"), "Warn")),
                     "soh": ((x.get("hardware") or {}).get("battery") or {}).get("soh_pct"),
                     "temp": max(temps) if temps else None})
    data = json.dumps(rows).replace("<", "\\u003c")
    with open(os.path.join(root, "fleet_dashboard.html"), "w", encoding="utf-8") as fh:
        fh.write(PAGE.replace("__DATA__", data))
    return rows
