#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
report_maker.py - builds the Urdu PDF + QR code from report.json (written by audit.py)

Output (in --out):
  Laptop_Report_[SERIAL]_[DATE].pdf   page 1: model / serial / date / score / verdict
                                      then the table, sections, AI note, photos, QR code
  QR_Code.png                         QR with a short summary (works offline)

Note: a QR code can only hold ~1 KB of text, so it carries the SUMMARY (model, serial,
score, verdict, main problems). The complete report is the PDF.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

from fpdf import FPDF
from fpdf.fonts import FontFace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bidi_fix import isolate, wrap  # noqa: E402

PHOTO_NAMES = [("Photo_Front.jpg", "سامنے کی تصویر"), ("Photo_Back.jpg", "پیچھے کی تصویر"),
               ("Photo_Bottom.jpg", "نیچے / اندرونی حصے کی تصویر"), ("Photo_Serial.jpg", "سیریل اسٹیکر کی تصویر")]

URDU_FONTS = ["/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
              "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
URDU_FONTS_BOLD = ["/usr/share/fonts/truetype/noto/NotoNaskhArabic-Bold.ttf",
                   "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf",
                   "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
LATIN_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
LATIN_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

COLORS = {"ok": (198, 239, 206), "warn": (255, 235, 156), "bad": (255, 199, 206), "na": (230, 230, 230)}
VERDICT_COLOR = {"YES": (0, 128, 0), "NO": (192, 0, 0), "NA": (120, 120, 120), "NEG": (200, 130, 0)}
VERDICT_EN = {"YES": "BUY (check the warnings first)", "NO": "DO NOT BUY", "NA": "UNDECIDED (not enough data)", "NEG": "NEGOTIATE (price cut)"}


def first_existing(paths):
    for p in paths:
        if os.path.exists(p):
            return p
    return None


def build_qr_payload(d):
    """Short ASCII summary (<= ~900 bytes) so every phone camera can read it."""
    m = d["meta"]
    lines = ["GHAZI & LUQMAN %s AUDIT" % m.get("mode", "laptop").upper(), "Model: %s %s" % (m["manufacturer"], m["model"]),
             "Serial: %s" % m["serial"], "Date: %s" % m["date"],
             "Score: %s" % ("%s/100" % d["score"] if d["score"] is not None else "n/a"),
             "Verdict: %s%s" % (VERDICT_EN[d["verdict"]], " - ADHURA/PARTIAL (coverage %s%%, manual %s)" % (
                 d.get("coverage_pct"), d.get("manual_status")) if d.get("partial") else ""), "Issues:"]
    n = 0
    for f in d["findings"]:
        if f["status"] in ("bad", "warn") and n < 12:
            lines.append("%s %s" % ("[X]" if f["status"] == "bad" else "[?]", f.get("short", f["key"])))
            n += 1
    if n == 0:
        lines.append("none found")
    lines.append("(estimate, not legal proof)")
    text = "\n".join(lines)
    return text.encode("ascii", "replace").decode("ascii")[:1000]


def make_qr(payload, path):
    """qrencode first (as requested), python 'qrcode' module as fallback."""
    if shutil.which("qrencode"):
        r = subprocess.run(["qrencode", "-o", path, "-l", "M", "-s", "6", "-m", "2"],
                           input=payload.encode(), capture_output=True)
        if r.returncode == 0 and os.path.exists(path):
            return path
    try:
        import qrcode
        qrcode.make(payload).save(path)
        return path
    except Exception as exc:
        print("QR نہیں بن سکا: %s" % exc, file=sys.stderr)
        return None


class UrduPDF(FPDF):
    def normalize_text(self, text):
        return "\n".join(isolate(t) for t in super().normalize_text(text).split("\n"))

    def footer(self):
        self.set_y(-12)
        self.set_font("Urdu", size=8)
        self.set_text_color(120, 120, 120)
        self.cell(0, 6, "GHAZI & LUQMAN Forensic Auditor Pro  |  %d" % self.page_no(), align="C")
        self.set_text_color(0, 0, 0)


def make_pdf(d, out_dir, photos_dir=None):
    import card
    import fonts
    nasta = fonts.pick()
    font = nasta[0] if nasta else first_existing(URDU_FONTS)
    if not font:
        raise RuntimeError("Urdu font نہیں ملا: 'sudo apt install fonts-noto-core' چلائیں")
    bold = nasta[1] if nasta else (first_existing(URDU_FONTS_BOLD) or font)
    tall = 1.45 if nasta else 1.0          # Nastaliq needs much more line height
    pdf = UrduPDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=16)
    pdf.add_font("Urdu", "", font)
    pdf.add_font("Urdu", "B", bold)
    if os.path.exists(LATIN_FONT):          # fallback for Latin letters / digits missing in the Urdu font
        pdf.add_font("Latin", "", LATIN_FONT)
        pdf.add_font("Latin", "B", LATIN_BOLD if os.path.exists(LATIN_BOLD) else LATIN_FONT)
        pdf.set_fallback_fonts(["Latin"])
    pdf.set_text_shaping(True)
    pdf.set_title("GHAZI & LUQMAN Forensic Audit")
    pdf.set_author("GHAZI & LUQMAN")
    m = d["meta"]
    W = pdf.w - pdf.l_margin - pdf.r_margin

    def line(text, size=11, style="", align="R", h=7, color=(0, 0, 0)):
        if nasta and size < 13:
            size, h = 13, max(h, 7)
        pdf.set_font("Urdu", style, size)
        pdf.set_text_color(*color)
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(W, h * tall, wrap(text, W - 4, pdf.get_string_width), align=align, new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(0, 0, 0)

    def heading(text):
        pdf.ln(3)
        pdf.set_fill_color(30, 60, 114)
        pdf.set_font("Urdu", "B", 13)
        pdf.set_text_color(255, 255, 255)
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(W, 9 * tall, text, align="R", fill=True, new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(0, 0, 0)
        pdf.set_fill_color(255, 255, 255)
        pdf.ln(1)

    if d.get("extras"):
        card.draw(pdf, d, W, line)

    # ---------- page 1 ----------
    pdf.add_page()
    brand = d.get("brand", {"en": "GHAZI & LUQMAN", "ur": "غازی اور لقمان"})
    pdf.set_font("Urdu", "B", 26)
    pdf.set_text_color(30, 60, 114)
    pdf.cell(W, 14, brand["en"], align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0, 0, 0)
    line("%s  |  فرانزک آڈٹ رپورٹ" % brand["ur"], 16, "B", "C", 10, (30, 60, 114))
    pdf.ln(2)
    pdf.set_fill_color(240, 244, 250)
    # label and value in separate cells: Latin values (serials, dates) mixed with Urdu in one
    # run get scrambled by the bidi algorithm
    for label, value in (("قسم", "%s (%s)" % (m.get("mode_name", ""), m.get("chassis", ""))),
                         ("ماڈل", "%s %s" % (m["manufacturer"], m["model"])), ("سیریل نمبر", m["serial"]),
                         ("تاریخ", m["date"])):
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Urdu", "", 13)
        pdf.cell(W - 38, 9 * tall, str(value), align="R")
        pdf.set_font("Urdu", "B", 13)
        pdf.cell(38, 9 * tall, label + ":", align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    score = "%s/100" % d["score"] if d["score"] is not None else "نامکمل"
    line("اسکور: %s   (ڈیٹا کوریج %s%%)" % (score, d["coverage"]), 15, "B", "R", 10)
    line(d["verdict_text"], 18, "B", "C", 14, VERDICT_COLOR[d["verdict"]])
    line(d["reason"], 11, "", "C", 7)
    pdf.ln(3)
    line(d["disclaimer"], 9, "", "R", 5, (110, 110, 110))
    if d.get("raw_sha256"):
        pdf.set_font("Urdu", "", 7)
        pdf.set_text_color(130, 130, 130)
        pdf.cell(W, 5, "Data fingerprint (SHA-256): %s" % d["raw_sha256"][:48], align="C", new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(0, 0, 0)

    # ---------- table ----------
    heading("جائزے کی تفصیل")
    pdf.set_font("Urdu", "B", 11)
    head = FontFace(emphasis="BOLD", color=(255, 255, 255), fill_color=(60, 60, 60))
    with pdf.table(col_widths=(16, 98, 22, 54), text_align=("CENTER", "RIGHT", "CENTER", "RIGHT"),
                   line_height=6 * tall, headings_style=head, width=W) as table:
        row = table.row()
        for h in ("خطرہ", "تفصیل", "حیثیت", "پرزہ"):
            row.cell(h)
        for f in d["findings"]:
            style = FontFace(fill_color=COLORS[f["status"]])
            row = table.row()
            row.cell(f["risk"], style=style)
            pdf.set_font("Urdu", "", 11)
            row.cell(wrap(f["detail"], W * 98 / 190 - 4, pdf.get_string_width))
            row.cell(f["status_plain"], style=style)
            row.cell(f["purza"])

    # ---------- sections ----------
    heading("1) دکاندار نے کیا کیا چھپایا ہو سکتا ہے؟")
    for t in d["hidden"]:
        line("• " + t, 10, "", "R", 6)
    heading("2) ہاتھ سے چیک لسٹ کا نتیجہ")
    for t in d["manual_lines"]:
        line("• " + t, 10, "", "R", 6)
    heading("3) اصل مارکیٹ ویلیو (اندازہ)")
    for t in d["value_lines"]:
        line(t, 10, "", "R", 6)
    heading("4) حتمی فیصلہ")
    line(d["verdict_text"], 15, "B", "R", 9, VERDICT_COLOR[d["verdict"]])
    line(d["reason"], 11, "", "R", 7)
    if d.get("ai_text"):
        heading("AI کی وضاحت (صرف تشریح)")
        for t in d["ai_text"].splitlines():
            if t.strip():
                line(t.replace("**", "").replace("#", "").strip(), 10, "", "R", 6)

    x = d.get("extras")
    if x:
        hw = x["hardware"]
        heading("اضافی جانچ اور خریدنے کا مشورہ")
        line("دھوکے کا خطرہ: %s" % {"Low": "کم", "Medium": "درمیانہ", "High": "زیادہ"}[x["risk"]], 15, "B", "R", 9)
        line(x["advice"], 14, "B", "L", 9)
        if x.get("urdu"):
            line(x["urdu"], 16, "B", "R", 10)
        for t in x["reasons"]:
            line("- " + t, 12, "B", "L", 7)
        line(x["manual"], 12, "B", "L", 7)
        if x.get("ai"):
            line("AI tashreeh:\n" + x["ai"], 12, "B", "L", 7)
        for name, status, detail in x["rows"]:
            line({"ok": "ٹھیک", "warn": "توجہ", "bad": "خرابی", "na": "معلوم نہیں"}[status], 14, "B", "R", 7)
            line("%s: %s" % (name, detail), 11, "B", "L", 6)
            pdf.ln(1)
        b, r, s = hw["battery"], hw["ram"], hw["storage"]
        if d["meta"].get("mode") != "desktop":
            line("Battery: design %s Wh, full %s Wh, SoH %s%%, cycles %s" % (b["design_wh"], b["full_wh"], b["soh_pct"], b["cycles"]), 11, "B", "L", 6)
        line("RAM slots: %s / %s" % (r["used"], r["total"] or "?"), 11, "B", "L", 6)
        for st in r["sticks"]:
            line("RAM stick: %s MB, %s, serial %s" % (st["size_mb"], st["speed"], st["serial"]), 11, "B", "L", 6)
        line("Storage: %s, serial %s, hours %s" % (s["model"], s["serial"], s["hours"]), 11, "B", "L", 6)
        for d_ in x.get("disks") or []:
            line("Drive %s: %s, %s, %s, serial %s" % (d_["name"], d_["model"], d_["size"], d_["tran"], d_["serial"]), 11, "B", "L", 6)
        soak_png = os.path.join(out_dir, "soak.png")
        if os.path.exists(soak_png):
            if os.path.exists(os.path.join(out_dir, "soak_idle")):
                line("IDLE / NO_LOAD graph: yeh stress test ka saboot nahi", 11, "B", "L", 7)
            if pdf.get_y() > pdf.h - 90:
                pdf.add_page()
            pdf.image(soak_png, x=pdf.l_margin, y=pdf.get_y() + 2, w=W)
            pdf.set_y(pdf.get_y() + W * 0.4 + 4)
        if x.get("investigator"):
            line("AI tafteesh (mashwara, saboot nahi):\n" + x["investigator"], 12, "", "L", 7)
        import forecast
        pdf.add_page()
        heading("سودا شیٹ: باقی عمر اور دکاندار سے سوال")
        for t in forecast.lines(x):
            line(t, 13, "B", "R", 8)
        for t in forecast.questions(x):
            line("• " + t, 13, "", "R", 8)
        qr_file = os.path.join(out_dir, "Passport_QR.png")
        if x.get("signed_qr") and os.path.exists(qr_file):
            if pdf.get_y() > pdf.h - 100:
                pdf.add_page()
            line("Signed passport QR (Ed25519, key %s)" % x["fingerprint"], 10, "B", "L", 7)
            if pdf.get_y() > pdf.h - 90:
                pdf.add_page()
            pdf.image(qr_file, x=pdf.l_margin, y=pdf.get_y() + 2, w=65)

    # ---------- photos ----------
    photos_dir = photos_dir or out_dir
    for fname, label in PHOTO_NAMES:
        path = os.path.join(photos_dir, fname)
        if not os.path.exists(path):
            continue
        try:
            from PIL import Image, ImageOps
            img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
            img.thumbnail((1600, 1600))
            tmp = os.path.join(tempfile.gettempdir(), "_pdf_" + fname)
            img.save(tmp, "JPEG", quality=85)
            pdf.add_page()
            heading(label + "  (%s)" % fname)
            ratio = img.height / img.width
            w = min(W, (pdf.h - pdf.get_y() - 25) / ratio)
            pdf.image(tmp, x=(pdf.w - w) / 2, y=pdf.get_y() + 2, w=w)
        except Exception as exc:
            print("تصویر %s شامل نہ ہو سکی: %s" % (fname, exc), file=sys.stderr)

    # ---------- QR ----------
    qr_path = make_qr(build_qr_payload(d), os.path.join(out_dir, "QR_Code.png"))
    pdf.add_page()
    heading("QR کوڈ")
    if qr_path:
        pdf.image(qr_path, x=(pdf.w - 70) / 2, y=pdf.get_y() + 4, w=70)
        pdf.set_y(pdf.get_y() + 78)
    line("موبائل کے کیمرے سے اسکین کریں: ماڈل، سیریل، اسکور اور اہم خرابیوں کا خلاصہ کھلے گا۔", 10, "", "C", 6)
    line("کیو آر میں صرف خلاصہ ہے۔ مکمل رپورٹ یہی فائل ہے۔", 9, "", "C", 6, (110, 110, 110))

    pdf_path = os.path.join(out_dir, "Laptop_Report_%s_%s.pdf" % (m["serial_safe"], m["date"]))
    pdf.output(pdf_path)
    return pdf_path, qr_path


def main(argv=None):
    ap = argparse.ArgumentParser(description="Make the PDF + QR from report.json")
    ap.add_argument("--report", default="Reports/report.json")
    ap.add_argument("--out", help="output folder (default: folder of report.json)")
    ap.add_argument("--photos", help="folder with Photo_*.jpg (default: same as --out)")
    a = ap.parse_args(argv)
    with open(a.report, encoding="utf-8") as fh:
        data = json.load(fh)
    out = a.out or os.path.dirname(os.path.abspath(a.report))
    os.makedirs(out, exist_ok=True)
    pdf_path, qr = make_pdf(data, out, a.photos)
    print("PDF: %s" % pdf_path)
    if qr:
        print("QR : %s" % qr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
