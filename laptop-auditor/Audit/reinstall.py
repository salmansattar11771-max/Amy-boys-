#!/usr/bin/env python3
"""Was Windows freshly installed (history wiped)? And what survives a reinstall."""
import datetime, os

import audit
import winforensics as w

SOFTWARE = "Windows/System32/config/SOFTWARE"
OLD_LOG = "Windows.old/Windows/System32/winevt/Logs/System.evtx"


def install_date(path):
    from Registry import Registry
    key = Registry.Registry(path).open("Microsoft\\Windows NT\\CurrentVersion")
    return datetime.date.fromtimestamp(key.value("InstallDate").value())


def inspect(mount):
    out = {"installed": None, "old": None}
    try:
        out["installed"] = install_date(os.path.join(mount, SOFTWARE)).isoformat()
    except Exception:            # missing or corrupt hive
        pass
    old = os.path.join(mount, OLD_LOG)
    if os.path.exists(old):
        try:
            out["old"] = w.parse_log(old, 20)
        except Exception:
            pass
    return out


def row(info, ssd_hours, today=None):
    today = today or audit.today()
    if not info or not info.get("installed"):
        return ("Windows history", "na", "install ki tareekh nahi mili; drive ka apna record (SMART) dekhein")
    days = (today - datetime.date.fromisoformat(info["installed"])).days
    text = "Windows %d din pehle install/upgrade hua" % days
    old = info.get("old")
    if old:
        found = ", ".join("%s: %d" % (w.LABELS[k], old[k]) for k in w.RULES if old[k])
        text += "; Windows.old ka purana log mila (%s)" % (found or "koi error nahi")
        if old["hw_fatal"] or old["disk_error"]:
            return ("Windows history", "bad", text)
    if days <= 90 and (ssd_hours or 0) > 1000:
        return ("Windows history", "warn",
                text + " jabke drive %d ghante chal chuki hai: purana error record mita ho sakta hai" % ssd_hours)
    return ("Windows history", "ok" if days > 90 else "na", text)
