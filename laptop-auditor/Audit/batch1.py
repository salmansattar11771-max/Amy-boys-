#!/usr/bin/env python3
"""Fraud risk, hardware passport, signed QR and buyer advice (rules decide, AI only explains)."""
import base64, hashlib, json, os, re, subprocess, tempfile

import audit
import pro

ADVICE = {"High": "AVOID (Risky / Masla Hai)", "Medium": "NEGOTIATE (Price Kam Karwayein)", "Low": "BUY (Theek Hai)"}
ADVISORY = ("Ethernet", "Network errors", "Firmware security", "fwupd", "TPM", "USB")    # settings or cabling
MANUAL = "Khud check karein: keyboard, dead pixel, body/hinge, awaz"


def risk(report, raw, rows):
    """Returns (level, reasons)."""
    f = {x["key"]: x for x in report.get("findings", [])}
    score, level, why = report.get("score"), 0, []

    def add(n, text):
        nonlocal level
        level = max(level, n)
        why.append(text)

    if report.get("verdict") == "NO":
        add(2, "main audit ka faisla: na khareedein")
    for key, label in (("mfgdate", "umar/tareekh dawe se match nahi"), ("sticker", "sticker serial BIOS se match nahi (shak)")):
        status = f.get(key, {}).get("status")
        if status == "bad" or (key == "mfgdate" and status == "warn"):
            add(2 if status == "bad" else 1, label)
        elif status == "warn":
            add(1, label)
    dumps = raw.get("os_minidumps") or 0
    if dumps:
        add(2 if dumps >= 10 else 1, "Windows crash (BSOD) files: %d" % dumps)
    for name, status, _ in rows:
        if status == "warn" and name.startswith(ADVISORY):
            continue
        if status == "bad":
            add(2, name + " fail")
        elif status == "warn":
            add(1, name + " par warning")
    if score is not None and score < 50:
        add(2, "score %s" % score)
    elif score is None or score < 80 or report.get("verdict") == "NA":
        add(1, "score kam ya data adhura")
    return ["Low", "Medium", "High"][level], why or ["koi khaas masla nahi mila"]


def hardware(raw):
    p = audit.parse_all(raw)
    bat, ssd = p.get("battery") or {}, p.get("ssd") or {}
    design, full = bat.get("design_wh"), bat.get("full_wh")
    slots = re.search(r"Number Of Devices:\s*(\d+)", raw.get("dmi_memory", ""))
    ram = p.get("ram") or []
    return {
        "battery": {"design_wh": design, "full_wh": full, "cycles": bat.get("cycles"),
                    "soh_pct": round(100 * full / design) if design and full else None},
        "ram": {"used": len(ram), "total": int(slots.group(1)) if slots else None,
                "sticks": [{k: r.get(k) for k in ("size_mb", "speed", "serial", "locator")} for r in ram]},
        "storage": {k: ssd.get(k) for k in ("model", "serial", "hours", "pct_used", "is_nvme")},
    }


def diff_hardware(old, new):
    a, b = hardware(old), hardware(new)
    changed = []
    if a["ram"]["sticks"] != b["ram"]["sticks"]:
        changed.append("RAM")
    if (a["storage"]["model"], a["storage"]["serial"]) != (b["storage"]["model"], b["storage"]["serial"]):
        changed.append("SSD")
    if a["battery"]["design_wh"] != b["battery"]["design_wh"]:
        changed.append("Battery")
    return changed


def ai_text(level, why):
    """Explanation from local Ollama; None if absent or RAM is low."""
    if audit.ram_gb() < 5:
        return None
    model = audit.pick_model()
    if not model:
        return None
    prompt = ("Used computer buyer ko 3 chhoti lines Roman Urdu me aur phir 3 lines English me samjhao. "
              "Phir dukandar se qeemat par baat ke 3 narm jumle likho. Faisla badalna mana hai. Nayi baat mat banao. Faisla: %s. Wajah: %s" % (ADVICE[level], "; ".join(why[:3])))
    try:
        reply = audit._ollama("/api/generate", {"model": model, "prompt": prompt, "stream": False}, timeout=420)
        return re.sub(r"<think>.*?</think>", "", reply.get("response", ""), flags=re.S).strip()[:1500] or None
    except Exception:
        return None


def signed_payload(data, keydir):
    """compact-json.base64(signature); returns None if signing is not possible."""
    os.makedirs(keydir, exist_ok=True)
    key, pub = os.path.join(keydir, "shop_private.pem"), os.path.join(keydir, "shop_public.pem")
    if not os.path.exists(key) and pro.cmd(["openssl", "genpkey", "-algorithm", "ed25519", "-out", key])[0] != 0:
        return None
    pro.cmd(["openssl", "pkey", "-in", key, "-pubout", "-out", pub])
    body = json.dumps(data, separators=(",", ":"), ensure_ascii=True, sort_keys=True)
    with tempfile.TemporaryDirectory() as d:
        src, sig = os.path.join(d, "m"), os.path.join(d, "s")
        with open(src, "w") as fh:
            fh.write(body)
        if pro.cmd(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", key, "-in", src, "-out", sig])[0] != 0:
            return None
        with open(sig, "rb") as fh:
            return body + "." + base64.urlsafe_b64encode(fh.read()).decode()


def verify_payload(text, pub):
    body, _, b64 = text.strip().rpartition(".")
    with tempfile.TemporaryDirectory() as d:
        src, sig = os.path.join(d, "m"), os.path.join(d, "s")
        try:
            raw_sig = base64.urlsafe_b64decode(b64)
        except ValueError:
            return False
        with open(src, "w") as fh:
            fh.write(body)
        with open(sig, "wb") as fh:
            fh.write(raw_sig)
        return subprocess.call(["openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", pub, "-in", src,
                                "-sigfile", sig], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0


def apply(folder, rows, keydir, use_ai=True):
    """Adds the new sections to report.json so report_maker can put them in the PDF."""
    with open(os.path.join(folder, "report.json"), encoding="utf-8") as fh:
        report = json.load(fh)
    with open(os.path.join(folder, "Raw_Data.json"), encoding="utf-8") as fh:
        raw = json.load(fh)
    level, why = risk(report, raw, rows)
    hw = hardware(raw)
    meta = report.get("meta", {})
    core = {"serial": meta.get("serial"), "model": meta.get("model"), "date": meta.get("date"),
            "score": report.get("score"), "risk": level, "soh": hw["battery"]["soh_pct"],
            "sha256": (report.get("raw_sha256") or "")[:32]}
    payload = signed_payload(core, keydir)
    qr = None
    if payload:
        try:
            import qrcode
            qr = os.path.join(folder, "Passport_QR.png")
            qrcode.make(payload).save(qr)
        except ImportError:
            qr = None
        with open(os.path.join(keydir, "shop_public.pem"), "rb") as fh:
            core["key_fingerprint"] = hashlib.sha256(fh.read()).hexdigest()[:16]
    text = ai_text(level, why) if use_ai else None
    report["extras"] = {"rows": rows, "risk": level, "reasons": why, "advice": ADVICE[level], "manual": MANUAL,
                        "ai": text, "hardware": hw, "signed_qr": bool(qr), "fingerprint": core.get("key_fingerprint")}
    with open(os.path.join(folder, "report.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(folder, "passport.json"), "w", encoding="utf-8") as fh:
        json.dump(dict(core, hardware=hw, qr_payload=payload), fh, ensure_ascii=False, indent=1)
    return report["extras"]
