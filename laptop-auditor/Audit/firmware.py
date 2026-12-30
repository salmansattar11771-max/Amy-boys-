#!/usr/bin/env python3
"""Computrace from firmware attributes, PCIe slot report."""
import glob, os, re


def computrace_auto(root="/sys/class/firmware-attributes"):
    """'disabled-permanent' | 'disabled' | 'enabled' | None when the firmware hides it."""
    for p in glob.glob(os.path.join(root, "*", "attributes", "*", "current_value")):
        if not re.search(r"computrace|absolute", os.path.basename(os.path.dirname(p)), re.I):
            continue
        try:
            with open(p) as fh:
                value = re.sub(r"[^a-z]", "", fh.read().lower())
        except OSError:
            continue
        if value.startswith("perm") and "disable" in value:
            return "disabled-permanent"
        if value in ("disable", "disabled", "deactivate", "deactivated"):
            return "disabled"
        if value in ("enable", "enabled", "activate", "activated"):
            return "enabled"
    return None


def parse_slots(text):
    out = []
    for block in (text or "").split("System Slot Information")[1:]:
        get = {k: (re.search(r"^\s*%s:\s*(.+)$" % k, block, re.M) or [None, "?"])[1].strip()
               for k in ("Designation", "Type", "Current Usage")}
        out.append(get)
    return out


def slot_row(text):
    slots = parse_slots(text)
    if not slots:
        return ("Expansion slots", "na", "firmware slot info nahi deta (tasdeeq nahi ho sakti)")
    return ("Expansion slots", "ok", "; ".join("%s (%s): %s" % (s["Designation"], s["Type"], s["Current Usage"])
                                                for s in slots) + " [firmware ka bayan]")
