#!/usr/bin/env python3
"""Windows Black Box: the previous owner's hardware-fault history, read offline and read-only.

Opens exactly two system files: Windows/System32/winevt/Logs/System.evtx and config/SYSTEM.
No user folder, document or password store is opened."""
import os, re, tempfile, time

import pro

EVTX = "Windows/System32/winevt/Logs/System.evtx"
HIVE = "Windows/System32/config/SYSTEM"
# (provider, event ids) -> bucket
RULES = {"hw_fatal": ("Microsoft-Windows-WHEA-Logger", {1, 18, 46}),
         "hw_corrected": ("Microsoft-Windows-WHEA-Logger", {17, 19, 47}),
         "power_loss": ("Microsoft-Windows-Kernel-Power", {41}),
         "bluescreen": ("Microsoft-Windows-WER-SystemErrorReporting", {1001}),
         "disk_error": ("disk", {7, 11, 51, 52, 153})}
LABELS = {"hw_fatal": "fatal hardware error (WHEA)", "hw_corrected": "corrected hardware error (WHEA)",
          "power_loss": "achanak band (Kernel-Power 41)", "bluescreen": "blue screen", "disk_error": "disk error"}


def classify(xml):
    """(bucket, date) for one event record, else None. Bad XML is ignored."""
    prov = re.search(r'<Provider Name="([^"]+)"', xml or "")
    eid = re.search(r"<EventID[^>]*>(\d+)</EventID>", xml or "")
    if not prov or not eid:
        return None
    for bucket, (name, ids) in RULES.items():
        if prov.group(1) == name and int(eid.group(1)) in ids:
            when = re.search(r'SystemTime="(\d{4}-\d\d-\d\d)', xml)
            return bucket, when.group(1) if when else None
    return None


def summarise(xmls, complete=True):
    out = {k: 0 for k in RULES}
    dates = []
    for x in xmls:
        hit = classify(x)
        if hit:
            out[hit[0]] += 1
            dates += [hit[1]] if hit[1] else []
    out.update(first=min(dates) if dates else None, last=max(dates) if dates else None, complete=complete)
    return out


def parse_log(path, budget=45):
    """Newest chunks first, stops after `budget` seconds so --auto stays fast."""
    import Evtx.Evtx as evtx
    xmls, start, complete = [], time.time(), True
    with evtx.Evtx(path) as log:
        for chunk in reversed(list(log.chunks())):
            if time.time() - start > budget:
                complete = False
                break
            try:
                for record in chunk.records():
                    xmls.append(record.xml())
            except Exception:        # damaged chunk: keep the rest
                complete = False
    return summarise(xmls, complete)


def row(s):
    if s is None:
        return ("Windows Black Box", "na", "Windows event log parha nahi ja saka (Linux, BitLocker ya khali disk)")
    found = ", ".join("%s: %d" % (LABELS[k], s[k]) for k in RULES if s[k])
    if s["hw_fatal"] or s["disk_error"] >= 5:
        status = "bad"
    elif s["hw_corrected"] >= 10 or s["bluescreen"] >= 3 or s["power_loss"] >= 10 or s["disk_error"]:
        status = "warn"
    else:
        status = "ok" if s["complete"] else "na"
    text = found or "WHEA/disk error nahi mila (crash dumps aur unsafe shutdowns alag gine jate hain)"
    if s["first"]:
        text += " (%s se %s)" % (s["first"], s["last"])
    if not s["complete"]:
        text += "; log ka sirf kuch hissa parha gaya"
    return ("Windows Black Box", status, text)


def annotate(row, dumps, unsafe):
    """A clean event log must not hide crash dumps or forced power-offs."""
    name, status, text = row
    notes = []
    if dumps:
        status = status if status == "bad" else "warn"
        notes.append("ATTENTION: crash (BSOD) dump files %d" % dumps)
    if unsafe and unsafe >= 20:
        notes.append("INFO: unsafe shutdowns %d" % unsafe)
    return (name, status, " | ".join([text] + notes))


def domain_info(read):
    """read(key, value) -> str or None. Indicators only."""
    cur = read("Select", "Current")
    base = "ControlSet%03d" % int(cur or 1)
    domain = read(base + "\\Services\\Tcpip\\Parameters", "Domain")
    azure = read(base + "\\Control\\CloudDomainJoin\\JoinInfo", None)
    return {"domain": domain or None, "entra": bool(azure)}


def read_hive(path):
    from Registry import Registry
    reg = Registry.Registry(path)

    def read(key, value):
        try:
            k = reg.open(key)
            if value is None:
                return "yes" if k.subkeys() or k.values() else None
            return k.value(value).value()
        except (Registry.RegistryKeyNotFoundException, Registry.RegistryValueNotFoundException):
            return None
    return domain_info(read)


def domain_row(info):
    if info is None:
        return ("Domain join", "na", "registry parhi nahi ja saki")
    if info["domain"] or info["entra"]:
        what = info["domain"] or "Entra/Azure AD"
        return ("Domain join", "warn", "shak: company domain nishani (%s); seller se remove karwayein" % what)
    return ("Domain join", "ok", "domain join ki nishani nahi mili (workgroup)")


def scan():
    """Returns (rows, summary or None) from the first NTFS partition that holds Windows."""
    for line in pro.cmd(["lsblk", "-rno", "PATH,FSTYPE"])[1].splitlines():
        if not line.endswith(" ntfs"):
            continue
        with tempfile.TemporaryDirectory() as point:
            if pro.cmd(pro.sudo(["mount", "-o", "ro", line.split()[0], point]))[0] != 0:
                continue
            try:
                if not os.path.isdir(os.path.join(point, "Windows", "System32")):
                    continue
                results = []
                for rel, fn in ((EVTX, parse_log), (HIVE, read_hive)):
                    try:
                        results.append(fn(os.path.join(point, rel)))
                    except Exception:    # missing, unreadable or corrupt file
                        results.append(None)
                import reinstall
                rows = [row(results[0]), domain_row(results[1])]
                return rows, results[0], reinstall.inspect(point)
            finally:
                pro.cmd(pro.sudo(["umount", point]))
    return [row(None), domain_row(None)], None, None


def worse(old, new):
    """For --compare: new hardware/disk errors since the earlier audit."""
    if not old or not new:
        return []
    return ["%s %d -> %d" % (LABELS[k], old[k], new[k]) for k in RULES if new.get(k, 0) > old.get(k, 0)]
