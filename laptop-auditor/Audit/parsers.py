#!/usr/bin/env python3
"""Pure parsers for external tool output. Each returns None or an empty result for unusable input."""
import json, re
import xml.etree.ElementTree as ET


def load(text):
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        return None


def fwupd(text):
    d = load(text)
    if not isinstance(d, dict) or not isinstance(d.get("SecurityAttributes"), list):
        return None
    attrs = [a for a in d["SecurityAttributes"] if isinstance(a, dict)]
    failed = [a.get("Name") or a.get("AppstreamId") for a in attrs
              if "success" not in (a.get("Flags") or []) and "missing-data" not in (a.get("Flags") or [])
              and "obsoleted" not in (a.get("Flags") or [])]
    hsi = re.search(r"HSI:(\d)(!?)", str(d.get("HostSecurityId", "")))
    level = int(hsi.group(1)) if hsi else None
    if level is None:       # HSI is the last level at which every check passes
        low = [a.get("HsiLevel") for a in attrs if a.get("HsiLevel") and "success" not in (a.get("Flags") or [])
               and "missing-data" not in (a.get("Flags") or [])]
        level = min(low) - 1 if low else None
    unsupported = [str(a.get("Name")) for a in attrs if a.get("HsiResult") == "not-supported"]
    return {"hsi": level, "unsupported": unsupported, "warnings": bool(hsi and hsi.group(2)),
            "failed": [str(f) for f in failed], "total": len(attrs)}


def edid(text):
    pnp = re.search(r"^\s*Manufacturer:\s*([A-Z]{3})\s*$", text or "", re.M)
    model = re.search(r"^\s*Model:\s*(\d+)\s*$", text or "", re.M)
    if not pnp or not model:
        return None
    year = re.search(r"(?:Made in: (?:week \d+ of )?|Model year:? )(\d{4})", text)
    res = re.search(r"DTD 1:\s+(\d+x\d+)", text)
    name = re.search(r"Display Product Name: '([^']*)'", text)
    bad = re.search(r"Checksum: 0x[0-9a-fA-F]+ \(should be", text)
    return {"pnp": pnp.group(1), "code": int(model.group(1)), "year": int(year.group(1)) if year else None,
            "resolution": res.group(1) if res else None, "name": name.group(1) if name else None,
            "checksum_ok": not bad}


def stui(text):
    d = load(text)
    if not isinstance(d, dict):
        return None

    def nums(group):
        out = []
        for v in (d.get(group) or {}).values():
            try:
                out.append(float(v))
            except (TypeError, ValueError):
                pass
        return out
    temps, freq = nums("Temp"), nums("Frequency")
    if not temps and not freq:
        return None
    return {"temp": max(temps) if temps else 0.0, "ghz": (sum(freq) / len(freq) / 1000) if freq else 0.0}


def thermal_summary(samples):
    """samples = [(sec, temp, ghz)]. Throttled = hot and clearly slower than the best seen."""
    if not samples:
        return None
    peak = max(s[2] for s in samples)
    slow = [s for s in samples if s[1] >= 85 and peak and s[2] < 0.8 * peak]
    return {"max_temp": max(s[1] for s in samples), "min_ghz": min(s[2] for s in samples),
            "max_ghz": peak, "throttled_samples": len(slow)}


def smart_log(text):
    d = load(text)
    if not isinstance(d, dict) or "critical_warning" not in d:
        return None
    return {k: int(d.get(k) or 0) for k in ("critical_warning", "media_errors", "num_err_log_entries", "percent_used")}


def error_log(text):
    d = load(text)
    if not isinstance(d, dict) or not isinstance(d.get("errors"), list):
        return None
    return sum(1 for e in d["errors"] if isinstance(e, dict) and e.get("error_count"))


def id_ctrl(text):
    d = load(text)
    if not isinstance(d, dict) or "mn" not in d:
        return None
    return {"model": str(d["mn"]).strip(), "serial": str(d.get("sn", "")).strip(), "firmware": str(d.get("fr", "")).strip()}


def self_test(text):
    d = load(text)
    if not isinstance(d, dict):
        return None
    items = d.get("List of Valid Reports") or d.get("results")
    if not isinstance(items, list):
        return None
    codes = [int(i.get("Self test result", i.get("result", 15))) for i in items if isinstance(i, dict)]
    return {"run": sum(c != 15 for c in codes), "failed": sum(c in (5, 6, 7) for c in codes)}


def smartctl_errors(text):
    if "No Errors Logged" in (text or ""):
        return 0
    m = re.search(r"(?:ATA Error Count|Error Information.*?entries):\s*(\d+)", text or "")
    return int(m.group(1)) if m else None


def smartctl_selftest(text):
    rows = re.findall(r"^#\s*\d+\s+.*$", text or "", re.M)
    if not rows:
        return {"run": 0, "failed": 0} if "No self-tests have been logged" in (text or "") else None
    return {"run": len(rows), "failed": sum(bool(re.search(r"read failure|Completed: |Fatal|electrical|servo", r)) for r in rows)}


def intel_gpu_top(text):
    samples = []
    decoder, pos, text = json.JSONDecoder(), 0, text or ""
    while True:
        pos = text.find("{", pos)
        if pos < 0:
            break
        try:
            obj, pos = decoder.raw_decode(text, pos)
        except ValueError:
            pos += 1
            continue
        if isinstance(obj, dict) and isinstance(obj.get("engines"), dict):
            samples.append(obj)
    if not samples:
        return None
    busy = [float(e.get("busy", 0)) for s in samples for e in s["engines"].values()]
    return {"samples": len(samples), "max_busy": max(busy) if busy else 0.0,
            "max_mhz": max(float((s.get("frequency") or {}).get("actual", 0)) for s in samples)}


def hwprobe(text):
    rows = [l.split(";") for l in (text or "").splitlines() if l.count(";") >= 6]
    if not rows:
        return None
    return {"devices": len(rows), "failed": ["%s (%s)" % (r[6], r[3]) for r in rows if r[2] in ("failed", "malfunc")]}


def lact(text):
    fields = dict((m.group(1).strip().lower(), m.group(2).strip())
                  for m in re.finditer(r"^\s*([A-Za-z][\w /()-]+):\s*(.+)$", text or "", re.M))
    keep = {k: v for k, v in fields.items() if re.search(r"vbios|vram|gpu|driver|temperature|bar|model", k)}
    return keep or None


def pts(text):
    try:
        root = ET.fromstring(text)
    except (ET.ParseError, TypeError):
        return None
    out = []
    for r in root.findall("Result"):
        try:
            out.append((r.findtext("Title", "?"), float(r.findtext("Data/Entry/Value")), r.findtext("Scale", "")))
        except (TypeError, ValueError):
            pass
    return out or None


def gpu_burn(text):
    gpus = dict((int(i), s) for i, s in re.findall(r"GPU (\d+)\((OK|FAULTY)\)", text or ""))
    final = re.findall(r"GPU (\d+): (OK|FAULTY)", text or "")
    gpus.update((int(i), s) for i, s in final)
    if not gpus:
        return None
    temps = [int(t) for t in re.findall(r"Temps: (\d+) C", text)] + [int(t) for t in re.findall(r"(\d+) C\b", text)]
    errors = [int(e) for e in re.findall(r"errors:\s*(\d+)", text)]
    return {"gpus": gpus, "max_temp": max(temps) if temps else None, "errors": max(errors) if errors else 0,
            "faulty": [i for i, s in gpus.items() if s == "FAULTY"]}


def uefi_report(text):
    rows = [[c.strip() for c in l.split("|")] for l in (text or "").splitlines() if l.count("|") >= 5]
    rows = [r for r in rows if r[0] != "Type"]
    if not rows:
        return None
    guids = [m for r in rows for m in re.findall(r"[0-9A-F]{8}(?:-[0-9A-F]{4}){3}-[0-9A-F]{12}", r[-1])]
    return {"volumes": sum(r[0] == "Volume" for r in rows), "files": sum(r[0] == "File" for r in rows),
            "intel_me": any(r[0] == "Region" and "ME" in (r[1] + r[-1]) for r in rows), "guids": len(set(guids)),
            "signed_sections": sum("signed" in (r[1] + r[-1]).lower() or "certificate" in r[-1].lower() for r in rows)}


def chipsec(text):
    out = {k: re.findall(r"\b%s: (.+)" % k, text or "") for k in ("PASSED", "FAILED", "WARNING")}
    return out if any(out.values()) else None
