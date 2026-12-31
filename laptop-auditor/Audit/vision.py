#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
vision.py - turns the 4 photos into evidence automatically

  Photo_Serial.jpg  -> tesseract OCR reads the sticker; compared with the serial the BIOS reports
  Photo_Front/Back/Bottom.jpg -> a LOCAL vision model (Ollama: qwen2.5vl:3b, fallback moondream)
                      looks for scratches, dents, cracks, missing screws, torn seal stickers.

The vision part is an ESTIMATE from a small model: it is shown as a warning to check by eye, it can
be wrong both ways. The OCR serial match is reliable when the photo is sharp and well lit.
"""
import base64
import difflib
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.request

PHOTO_KEYS = ("Front", "Back", "Bottom", "Serial")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
VISION_PROMPT = (
    "You inspect a photo of a used laptop or PC for a buyer. Answer ONLY with JSON, no other text, like: "
    '{"scratches": false, "dents": false, "cracks": false, "missing_screws": false, '
    '"torn_seal_stickers": false, "dirty_or_worn": false, "notes": "one short sentence"}. '
    "Set a field to true only if you can clearly see it in the photo."
)
FLAG_LABELS = {"scratches": "kharashen", "dents": "dent", "cracks": "darar", "missing_screws": "screws gaib",
               "torn_seal_stickers": "seal sticker phata", "dirty_or_worn": "ghisa hua/ganda"}


def mem_available_gb():
    try:
        with open("/proc/meminfo") as fh:
            for line in fh:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) / 1024.0 / 1024.0
    except OSError:
        pass
    return 0.0


def norm_serial(s):
    """Upper-case alphanumerics, with look-alikes unified (O/0, I/L/1) so OCR slips do not matter."""
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper()).translate(str.maketrans("OIL", "011"))


# ------------------------------------------------------------------ OCR
def preprocess(path):
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(path)).convert("L")
    im = ImageOps.autocontrast(im)
    if im.width < 1800:
        f = 1800.0 / im.width
        im = im.resize((int(im.width * f), int(im.height * f)))
    tmp = os.path.join(tempfile.mkdtemp(), "ocr.png")
    im.save(tmp)
    return tmp


def ocr_text(path):
    if not shutil.which("tesseract"):
        return ""
    best = ""
    img = preprocess(path)
    for psm in ("6", "11"):
        try:
            r = subprocess.run(["tesseract", img, "stdout", "--psm", psm, "-l", "eng"],
                               capture_output=True, text=True, timeout=90, errors="replace")
            if len(r.stdout) > len(best):
                best = r.stdout if not best else best + "\n" + r.stdout
        except Exception:
            continue
    return best


def serial_candidates(text):
    """Strings on the sticker that look like a serial number (>=6 chars, mostly digits+letters)."""
    cands = []
    for m in re.finditer(r"(?:S/?N|SN|SERIAL(?: NUMBER)?|SERVICE TAG)\s*[:#.\-]?\s*([A-Z0-9\-]{6,24})", text.upper()):
        cands.append(m.group(1))
    for tok in re.findall(r"[A-Z0-9][A-Z0-9\-]{5,23}", text.upper()):
        digits = sum(c.isdigit() for c in tok)
        if digits >= 3 and tok not in cands:
            cands.append(tok)
    seen, out = set(), []
    for c in cands:
        k = norm_serial(c)
        if k and k not in seen:
            seen.add(k)
            out.append(c.strip("-"))
    return out[:12]


def match_serial(cands, dmi_serial):
    """Returns (matched_candidate_or_None, best_candidate_or_None)."""
    want = norm_serial(dmi_serial)
    best, best_ratio = None, 0.0
    for c in cands:
        got = norm_serial(c)
        if want and (got == want or want in got):
            return c, c
        ratio = difflib.SequenceMatcher(None, want, got).ratio() if want else 0
        if ratio > best_ratio:
            best, best_ratio = c, ratio
    got = norm_serial(best)
    if len(want) >= 7 and len(got) == len(want):      # exactly one known OCR slip (e.g. 3 read as S)
        diff = [{x, y} for x, y in zip(want, got) if x != y]
        if len(diff) == 1 and diff[0] in ({"3", "S"}, {"5", "S"}, {"8", "B"}, {"6", "G"}):
            return best, best
    return None, best or (cands[0] if cands else None)


def read_serial_photo(path, dmi_serial=""):
    text = ocr_text(path)
    cands = serial_candidates(text)
    matched, best = match_serial(cands, dmi_serial)
    return {"text_chars": len(text), "candidates": cands, "matched": matched, "best": best}


# --------------------------------------------------------- vision model
def parse_json_reply(text):
    """Small models wrap JSON in prose or ``` fences: pull the first {...} out. Pure function."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    out = {k: bool(data.get(k)) for k in FLAG_LABELS}
    out["notes"] = str(data.get("notes", ""))[:200]
    return out


def ollama_models():
    try:
        with urllib.request.urlopen(OLLAMA_URL + "/api/tags", timeout=4) as r:
            return [m["name"] for m in json.loads(r.read().decode()).get("models", [])]
    except Exception:
        return []


def pick_vision_model(installed=None, avail_gb=None):
    """qwen2.5vl:3b needs ~5 GB free RAM; below that use moondream; below ~2.5 GB skip vision."""
    installed = ollama_models() if installed is None else installed
    avail = mem_available_gb() if avail_gb is None else avail_gb
    forced = os.environ.get("AUDIT_VISION_MODEL")
    if forced and forced in installed:
        return forced
    for need, name in ((7.0, "qwen3-vl:4b"), (3.5, "qwen3-vl:2b")):
        if avail >= need and name in installed:
            return name
    if avail >= 4.8 and "qwen2.5vl:3b" in installed:
        return "qwen2.5vl:3b"
    if avail >= 2.5 and "moondream:latest" in installed:
        return "moondream:latest"
    if avail >= 2.5 and "moondream" in installed:
        return "moondream"
    return None


def describe_photo(path, model, timeout=420):
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    im.thumbnail((896, 896))
    tmp = os.path.join(tempfile.mkdtemp(), "v.jpg")
    im.save(tmp, "JPEG", quality=85)
    with open(tmp, "rb") as fh:
        b64 = base64.b64encode(fh.read()).decode()
    payload = {"model": model, "prompt": VISION_PROMPT, "images": [b64], "stream": False, "keep_alive": 0,
               "options": {"temperature": 0.1, "num_ctx": 4096}}
    req = urllib.request.Request(OLLAMA_URL + "/api/generate", data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return parse_json_reply(json.loads(resp.read().decode()).get("response", ""))


def analyze_photos(photo_dir, dmi_serial="", use_vision=True):
    """Everything found in photo_dir -> {'serial': {...}, 'photos': {'Front': {...}}, 'model': name}."""
    res = {"serial": None, "photos": {}, "model": None}
    serial_jpg = os.path.join(photo_dir, "Photo_Serial.jpg")
    if os.path.exists(serial_jpg):
        try:
            res["serial"] = read_serial_photo(serial_jpg, dmi_serial)
        except Exception as exc:
            res["serial"] = {"error": str(exc)}
    if use_vision:
        model = pick_vision_model()
        res["model"] = model
        if model:
            for key in ("Front", "Back", "Bottom"):
                path = os.path.join(photo_dir, "Photo_%s.jpg" % key)
                if os.path.exists(path):
                    try:
                        r = describe_photo(path, model)
                        if r:
                            res["photos"][key] = r
                    except Exception as exc:
                        res["photos"][key] = {"error": str(exc)[:120]}
    return res


def photo_summary(analysis):
    """-> (flag_labels_found, notes) over all analysed photos."""
    flags, notes = [], []
    for key, r in (analysis.get("photos") or {}).items():
        if "error" in r:
            continue
        for f, label in FLAG_LABELS.items():
            if r.get(f):
                flags.append("%s (%s)" % (label, key))
        if r.get("notes"):
            notes.append("%s: %s" % (key, r["notes"]))
    return flags, notes
