#!/usr/bin/env python3
"""Offline hardware databases on the USB: PCI IDs, CPU specs, linuxhw drive and screen reports."""
import argparse, csv, io, os, re, sqlite3, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "db", "hw.sqlite")
RAW = "https://raw.githubusercontent.com/"
SOURCES = {"pci": RAW + "pciutils/pciids/master/pci.ids",
           "intel": RAW + "felixsteinke/cpu-spec-dataset/main/dataset/intel-cpus.csv",
           "amd": RAW + "felixsteinke/cpu-spec-dataset/main/dataset/amd-cpus.csv",
           "nvme": RAW + "linuxhw/SMART/master/All_NVMe.md", "ssd": RAW + "linuxhw/SMART/master/All_SSD.md",
           "hdd": RAW + "linuxhw/SMART/master/All_HDD.md", "edid": RAW + "linuxhw/EDID/master/DigitalDisplay.md"}


def md_rows(text):
    rows = [[c.strip() for c in line.strip().strip("|").split("|")] for line in text.splitlines() if line.startswith("|")]
    if not rows:
        return []
    head = rows[0]
    return [dict(zip(head, r)) for r in rows[1:] if len(r) == len(head) and not set(r[0]) <= set("-: ")]


def parse_pci(text):
    vendor = None
    for line in text.splitlines():
        if line.startswith("C "):
            break
        m = re.match(r"^(\t?)([0-9a-f]{4})\s+(.+)$", line)
        if m and not m.group(1):
            vendor = (m.group(2), m.group(3))
        elif m and vendor:
            yield vendor[0] + ":" + m.group(2), vendor[1] + " " + m.group(3)


def cpu_rows(text):
    for r in csv.DictReader(io.StringIO(text)):
        name = r.get("CpuName") or r.get("Name")
        if name:
            yield (cpu_key(name), name, r.get("TDP") or r.get("Processor Base Power") or r.get("Default TDP") or "",
                   r.get("Total Cores") or r.get("# of CPU Cores") or "")


def cpu_key(name):
    m = re.search(r"\b(i[3579]-\d[A-Z0-9]{2,6}|m[357]-\d\w+|\d{4}[A-Z]{1,3}|[A-Z]\d{4}[A-Z]?|\d{3}[A-Z]{1,2})\b", name)
    return (m.group(1) if m else name).lower()


NOTES = [
    ("WHEA hardware error", "Windows logs processor, memory and PCIe hardware errors as Microsoft-Windows-WHEA-Logger."),
    ("Kernel-Power 41", "Windows restarted without a clean shutdown: power cut, held button, crash or power fault."),
    ("SSD percentage used", "Vendor estimate of rated write endurance consumed. 100 does not mean failure."),
    ("HSI firmware security", "HSI:0 means firmware security settings are weak, for example Secure Boot off."),
    ("rfkill blocked wifi bluetooth", "Airplane mode or a hardware switch blocks radios. Turn it off and retest."),
    ("Ethernet 100 Mb/s link drop", "Often a cable, router port or replugging. Retest with another cable."),
]


def index(db):
    """One full-text index over every source."""
    db.executemany("INSERT INTO docs VALUES('note',?,?)", NOTES)
    db.execute("INSERT INTO docs SELECT 'pci', id, name FROM pci")
    db.execute("INSERT INTO docs SELECT 'cpu', name, 'TDP ' || tdp || ', cores ' || cores FROM cpu")
    db.execute("INSERT INTO docs SELECT 'smart', model, 'samples ' || COUNT(*) || ', avg power-on days ' || "
               "CAST(AVG(days) AS INT) || ', with errors ' || SUM(err>0) FROM smart GROUP BY model")
    db.execute("INSERT INTO docs SELECT 'edid', model, 'made ' || made || ', ' || inch || ' inch, ' || res FROM edid")


def search(text, path=DB, limit=5):
    words = re.findall(r"[A-Za-z0-9]+", str(text))[:8]
    if not words or not os.path.exists(path):
        return []
    q = " OR ".join('"%s"' % w for w in words)
    try:
        return ["%s %s: %s" % r for r in query(
            "SELECT kind, title, body FROM docs WHERE docs MATCH ? ORDER BY rank LIMIT %d" % int(limit), (q,), path)]
    except sqlite3.OperationalError:
        return []


def lookup_edid(pnp, code, path=DB):
    r = query("SELECT model, made, inch, res FROM edid WHERE upper(model)=?", ("%s%04X" % (str(pnp).upper(), int(code)),), path)
    return dict(zip(("model", "made", "inch", "res"), r[0])) if r else None


def build(fetch, path=DB):
    """fetch(url) -> text. Returns names of sources that failed."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".new"
    if os.path.exists(tmp):
        os.remove(tmp)
    db, failed = sqlite3.connect(tmp), []
    db.executescript("CREATE TABLE pci(id TEXT, name TEXT); CREATE TABLE cpu(key TEXT, name TEXT, tdp TEXT, cores TEXT);"
                     "CREATE TABLE smart(model TEXT, days REAL, err INTEGER); CREATE TABLE edid(model TEXT, made TEXT, inch TEXT, res TEXT);"
                     "CREATE VIRTUAL TABLE docs USING fts5(kind, title, body);")
    for kind, url in SOURCES.items():
        try:
            text = fetch(url)
        except OSError:
            failed.append(kind)
            continue
        if kind == "pci":
            db.executemany("INSERT INTO pci VALUES(?,?)", parse_pci(text))
        elif kind in ("intel", "amd"):
            db.executemany("INSERT INTO cpu VALUES(?,?,?,?)", cpu_rows(text))
        elif kind == "edid":
            db.executemany("INSERT INTO edid VALUES(?,?,?,?)",
                           ((r.get("Model"), r.get("Made"), r.get("Inch"), r.get("Res")) for r in md_rows(text)))
        else:
            db.executemany("INSERT INTO smart VALUES(?,?,?)",
                           ((r.get("Model", "").rstrip(". "), float(r["Days"]), int(r["Err"])) for r in md_rows(text)
                            if r.get("Days", "").isdigit() and r.get("Err", "").isdigit()))
    index(db)
    db.commit()
    db.close()
    os.replace(tmp, path)
    return failed


def query(sql, args, path=DB):
    if not os.path.exists(path):
        return []
    db = sqlite3.connect(path)
    try:
        return db.execute(sql, args).fetchall()
    finally:
        db.close()


def lookup_pci(ident, path=DB):
    r = query("SELECT name FROM pci WHERE id=?", (str(ident).lower(),), path)
    return r[0][0] if r else None


def lookup_cpu(name, path=DB):
    r = query("SELECT name, tdp, cores FROM cpu WHERE key=?", (cpu_key(str(name)),), path)
    return dict(zip(("name", "tdp", "cores"), r[0])) if r else None


def lookup_smart(model, path=DB):
    """Community samples only: small counts mean little."""
    full = str(model).strip()
    # the most specific word (letters and digits) identifies the model; capacity words do not
    codes = [w for w in full.split() if re.search(r"\d", w) and len(w) >= 5 and not re.fullmatch(r"\d+[GT]B", w)]
    if not full:
        return None
    r = query("SELECT COUNT(*), AVG(days), SUM(err>0) FROM smart WHERE length(model)>=6 AND "
              "(instr(?, model)>0 OR (?<>'' AND instr(model, ?)>0))",
              (full, max(codes, key=len, default=""), max(codes, key=len, default="")), path)
    n, days, bad = r[0] if r else (0, None, None)
    return {"samples": n, "avg_power_on_days": round(days), "drives_with_errors": bad} if n else None


def download(url):
    with urllib.request.urlopen(url, timeout=180) as resp:
        return resp.read().decode("utf-8", "replace")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Build the offline database (needs internet once)")
    ap.parse_args()
    bad = build(download)
    print("Database: %s (%.1f MB)%s" % (DB, os.path.getsize(DB) / 1e6, " ; nahi utre: %s" % bad if bad else ""))
