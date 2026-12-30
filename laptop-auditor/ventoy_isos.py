#!/usr/bin/env python3
"""python3 ventoy_isos.py [USB folder]  - which rescue ISOs are on the Ventoy stick, and where to get the rest.
Nothing is downloaded: get each ISO from its official page and copy it to the USB."""
import os, sys

PACK = [("memtest", "Memtest86+ (RAM, OS ke baghair)", "https://memtest.org"),
        ("systemrescue", "SystemRescue (repair)", "https://www.system-rescue.org"),
        ("rescuezilla", "Rescuezilla (backup/clone)", "https://github.com/rescuezilla/rescuezilla/releases"),
        ("shredos", "ShredOS (drive wipe: DATA MIT JATA HAI)", "https://github.com/PartialVolume/shredos.x86_64/releases")]


def status(folder):
    names = [n.lower() for n in os.listdir(folder) if n.lower().endswith((".iso", ".img"))]
    return [(label, any(key in n for n in names), url) for key, label, url in PACK]


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
    for label, present, url in status(target):
        print("%s  %s\n      %s" % ("[HAI]  " if present else "[NAHI] ", label, url))
