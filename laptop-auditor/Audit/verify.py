#!/usr/bin/env python3
"""python3 Audit/verify.py Reports/<time>   -> checks every signature with that folder's shop_public.pem."""
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import batch1  # noqa: E402
import extras  # noqa: E402


def check(folder):
    """[(file, True/False)]. passport.json is checked as a whole file and through its QR payload."""
    pub = os.path.join(folder, "shop_public.pem")
    paths = [os.path.join(folder, n) for n in ("report.json", "passport.json")] + glob.glob(os.path.join(folder, "*.pdf"))
    out = [(os.path.basename(p), os.path.exists(p + ".sig") and extras.verify(p, pub)) for p in paths]
    try:
        with open(os.path.join(folder, "passport.json"), encoding="utf-8") as fh:
            payload = json.load(fh).get("qr_payload")
        out.append(("passport QR", bool(payload and batch1.verify_payload(payload, pub))))
    except (OSError, ValueError):
        out.append(("passport QR", False))
    return out


def main(argv=None):
    folder = (argv or sys.argv[1:] or ["."])[0]
    results = check(folder)
    for name, ok in results:
        print("%-45s %s" % (name, "OK" if ok else "FAIL / signature nahi"))
    return 0 if all(ok for _, ok in results) else 1


if __name__ == "__main__":
    sys.exit(main())
