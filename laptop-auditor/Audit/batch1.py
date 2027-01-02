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


def load_manual(folder):
    try:
        with open(os.path.join(folder, "manual_checks.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def selftest_from_nvme(report, folder):
    """smartctl may still say 'in progress': the NVMe self-test log holds the finished results."""
    try:
        with open(os.path.join(folder, "nvme_deep.json"), encoding="utf-8") as fh:
            drives = json.load(fh)
        runs = [r["Self test result"] for d in drives.values()
                for r in json.loads(d["self-test-log"])["List of Valid Reports"] if r.get("Self test result") != 15]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return
    if not runs:
        return
    status = "ok" if all(r == 0 for r in runs) else "warn"
    for f in report.get("findings", []):
        if f["key"] == "selftest":
            f.update(status=status, detail="NVMe self-test log: %d test, %d pass" % (len(runs), runs.count(0)),
                     status_label=audit.STATUS_LABEL[status], status_plain=audit.STATUS_PLAIN[status],
                     risk=audit.RISK_LABEL[status])


def unify(report, raw, rows, checks):
    """ONE decision from automatic results + manual checks. Safe to run again on the same report."""
    auto = report.setdefault("auto", {k: report.get(k) for k in ("score", "verdict", "reason", "coverage", "value_lines")})
    level, why = risk(dict(report, score=auto["score"], verdict=auto["verdict"]), raw, rows)
    n = ["Low", "Medium", "High"].index(level)
    items = (checks or {}).get("items") or {}
    fails = [i for i in items.values() if i["status"] == "FAIL"]
    major = [i for i in fails if i.get("major")]
    items_all, items = items, {k: v for k, v in items.items() if v["status"] != "NOT_PRESENT"}
    done = sum(i["status"] in ("PASS", "FAIL") for i in items.values())
    incomplete = checks is not None and done < len(items)
    if fails:
        n = max(n, 2 if major else 1)
        why = [x for x in why if x != "koi khaas masla nahi mila"] + ["manual FAIL: " + i["name"] for i in fails]
    level = ["Low", "Medium", "High"][n]
    if auto["verdict"] == "NA":
        verdict = "NO" if major else "NA"
    else:
        verdict = ("YES", "NEG", "NO")[n]
    score = auto["score"]
    if score is not None and fails:
        score = max(0, min(score - 25 * len(major) - 8 * (len(fails) - len(major)), 64 if major else 89))
    notes = [x for x in why if x != "koi khaas masla nahi mila"]
    reason = auto["reason"] if verdict == auto["verdict"] and not fails else "; ".join(notes) or auto["reason"]
    text = audit.VERDICT_TEXT[verdict]
    if incomplete:
        text += " - manual test ADHURA"
        reason += " | خبردار: ہاتھ والا ٹیسٹ %d/%d ہوا" % (done, len(items))
    findings = [f for f in report.get("findings", []) if not f["key"].startswith("m_")
                and not (checks is not None and f["key"].startswith("q") and f["status"] == "na")]
    for key, i in items_all.items():
        st = {"PASS": "ok", "FAIL": "bad" if i.get("major") else "warn"}.get(i["status"], "na")
        findings.append({"key": "m_" + key, "purza": "Manual: " + i["name"], "status": st, "weight": 0,
                         "detail": i["status"] + (": " + i["note"] if i.get("note") else ""),
                         "short": "Manual %s %s" % (i["name"], i["status"]), "status_label": audit.STATUS_LABEL[st],
                         "status_plain": audit.STATUS_PLAIN[st], "risk": audit.RISK_LABEL[st]})
    lines = list(auto["value_lines"] or [])
    if fails:
        lines.append("Manual kharabi: qeemat kam az kam %d%% kam karwayein%s" % (
            min(50, 15 * len(major) + 5 * (len(fails) - len(major))), " (behtar hai na khareedein)" if major else ""))
    coverage = auto["coverage"]
    if checks is not None and coverage is not None and items:
        coverage = round(coverage * (0.7 + 0.3 * done / len(items)))
    manual_status = "NOT_RUN" if checks is None else "INCOMPLETE" if incomplete else "COMPLETE"
    partial = manual_status != "COMPLETE" or (coverage or 0) < 90
    if partial and "ADHURA" not in text:
        text += " - ADHURA (coverage %s%%)" % coverage
    issues = ["%s: %s" % (f["purza"], f.get("short") or f["status"]) for f in findings if f["status"] in ("warn", "bad")]
    report.update(auto_score=auto["score"], coverage_pct=coverage, final_status=verdict, risk_level=level,
                  price_cut_guidance=lines, issues_list=issues, manual_status=manual_status, partial=partial,
                  score=score, verdict=verdict, verdict_text=text, reason=reason, findings=findings,
                  value_lines=lines, coverage=coverage, manual_complete=checks is not None and not incomplete)
    if checks is not None:
        report["manual_lines"] = ["%s: %s%s" % (i["name"], i["status"], " (%s)" % i["note"] if i.get("note") else "")
                                  for i in items.values()]
    hidden = ["%s: %s" % (f["purza"], f["detail"]) for f in findings
              if f["status"] in ("warn", "bad") and not f["key"].startswith("q")]
    if hidden:
        report["hidden"] = hidden
    return level, why or ["koi khaas masla nahi mila"]


def apply(folder, rows, keydir, use_ai=True):
    """Adds the new sections to report.json so report_maker can put them in the PDF."""
    with open(os.path.join(folder, "report.json"), encoding="utf-8") as fh:
        report = json.load(fh)
    with open(os.path.join(folder, "Raw_Data.json"), encoding="utf-8") as fh:
        raw = json.load(fh)
    checks = load_manual(folder)
    report["crash_dumps"] = raw.get("os_minidumps") or 0
    report["unsafe_shutdowns"] = (audit.parse_all(raw).get("ssd") or {}).get("unsafe") or 0
    selftest_from_nvme(report, folder)
    level, why = unify(report, raw, rows, checks)
    hw = hardware(raw)
    meta = report.get("meta", {})
    core = {"serial": meta.get("serial"), "model": meta.get("model"), "date": meta.get("date"),
            "score": report.get("score"), "verdict": report.get("verdict"), "risk": level, "soh": hw["battery"]["soh_pct"],
            "sha256": (report.get("raw_sha256") or "")[:32], "coverage": report.get("coverage_pct"),
            "manual": report.get("manual_status")}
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
    report["extras"] = {"rows": rows, "risk": level, "reasons": why, "advice": "DATA KAM: faisla nahi" if report.get("verdict") == "NA" else ADVICE[level] + (" - ADHURA (poori jaanch nahi)" if report.get("partial") else ""),
                        "manual": MANUAL if not checks else "Manual: %(done)d/%(total)d | PASS: %(pass)d | FAIL: %(fail)d | NOT_TESTED/SKIP: %(skipped)d" % checks["counts"],
                        "ai": text, "hardware": hw, "signed_qr": bool(qr), "fingerprint": core.get("key_fingerprint")}
    with open(os.path.join(folder, "report.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(folder, "passport.json"), "w", encoding="utf-8") as fh:
        json.dump(dict(core, hardware=hw, qr_payload=payload), fh, ensure_ascii=False, indent=1)
    return report["extras"]
