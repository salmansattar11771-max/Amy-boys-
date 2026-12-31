#!/usr/bin/env python3
"""Branded nwipe.conf for ShredOS certificates. Not yet verified on a real ShredOS boot."""
import argparse, datetime, os, re, sys

KEYS = ("Business_Name", "Business_Address", "Contact_Name", "Contact_Phone", "Technician", "Report_ID", "Date")


def clean(value):
    return re.sub(r'["\\\r\n;{}]', " ", str(value))[:120].strip()


def generate(technician, report_id="", address="", contact="", phone="", date=None):
    values = dict(zip(KEYS, ("GHAZI & LUQMAN", address, contact, phone, technician, report_id,
                             date or datetime.date.today().isoformat())))
    body = "".join('  %s = "%s";\n' % (k, clean(v)) for k, v in values.items())
    return "Organisation_Details :\n{\n%s};\n" % body


def validate(text):
    if not re.fullmatch(r'Organisation_Details :\n\{\n(  \w+ = "[^"\n]*";\n)+\};\n', text or ""):
        return False
    return all('  %s = "' % k in text for k in KEYS) and '  Technician = ""' not in text


def verify_usb(folder):
    """What is missing on the Ventoy stick for a ShredOS wipe."""
    isos = os.path.join(folder, "ISOs")
    missing = []
    if not (os.path.isdir(isos) and any(n.lower().startswith("shredos") and n.endswith((".iso", ".img")) for n in os.listdir(isos))):
        missing.append("ISOs/shredos*.iso")
    if not os.path.isfile(os.path.join(folder, "nwipe.conf")):
        missing.append("nwipe.conf")
    return missing


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Make nwipe.conf")
    ap.add_argument("usb")
    ap.add_argument("--technician", required=True)
    ap.add_argument("--report-id", default="")
    a = ap.parse_args()
    text = generate(a.technician, a.report_id)
    if not validate(text):
        sys.exit("config ghalat")
    with open(os.path.join(a.usb, "nwipe.conf"), "w", encoding="utf-8") as fh:
        fh.write(text)
    print("Likh diya. Kami: %s" % (verify_usb(a.usb) or "koi nahi"))
