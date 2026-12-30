#!/usr/bin/env python3
"""python3 verify_report.py passport.json shop_public.pem   (or a text file holding the scanned QR)"""
import json, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "Audit"))
import batch1  # noqa: E402

with open(sys.argv[1], encoding="utf-8") as fh:
    text = fh.read()
if sys.argv[1].endswith("passport.json"):
    text = json.loads(text).get("qr_payload") or ""
ok = batch1.verify_payload(text, sys.argv[2])
print("ASLI: " + text.rpartition(".")[0] if ok else "SHAK: signature match nahi hui")
sys.exit(0 if ok else 1)
