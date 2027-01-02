#!/usr/bin/env python3
"""One-glance Urdu health card (first page of the PDF)."""
RISK = {"Low": ("خرید سکتے ہیں", (20, 130, 60)), "Medium": ("خریدیں مگر قیمت کم کروائیں", (200, 130, 0)),
        "High": ("نہ خریدیں", (190, 30, 30))}


def tiles(x):
    hw, hist = x.get("hardware") or {}, x.get("windows_history")
    soh, st = (hw.get("battery") or {}).get("soh_pct"), hw.get("storage") or {}
    errors = None if not hist else sum(hist.get(k, 0) for k in ("hw_fatal", "disk_error"))
    show = lambda v, f="%s": "معلوم نہیں" if v is None else f % v
    return [("بیٹری کی صحت", show(soh, "%s%%")),
            ("ڈرائیو کے گھنٹے", show(st.get("hours"))),
            ("ڈرائیو استعمال شدہ", show(st.get("pct_used"), "%s%%")),
            ("ڈرائیو/ہارڈویئر ایرر", show(errors))]


def draw(pdf, data, width, line):
    x = data["extras"]
    text, color = RISK[x["risk"]]
    pdf.add_page()
    line("مشین کی صحت کا کارڈ", 24, "B", "C", 16, (30, 60, 114))
    line("%s %s" % (data["meta"].get("manufacturer", ""), data["meta"].get("model", "")), 13, "", "C", 9)
    pdf.set_fill_color(*color)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Urdu", "B", 28)
    pdf.cell(width, 30, text, align="C", fill=True, new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0, 0, 0)
    pdf.ln(6)
    if data.get("partial") or data.get("manual_complete") is False:
        line("خبردار: جانچ ادھوری ہے", 14, "B", "C", 9, (190, 30, 30))
    half, top = (width - 6) / 2, pdf.get_y()
    for i, (label, value) in enumerate(tiles(x)):
        left, y = pdf.l_margin + (i % 2) * (half + 6), top + (i // 2) * 46
        pdf.set_fill_color(240, 244, 250)
        pdf.rect(left, y, half, 40, style="F")
        for text_, size, style, dy in ((label, 14, "", 3), (value, 22, "B", 20)):
            pdf.set_font("Urdu", style, size)
            pdf.set_xy(left, y + dy)
            pdf.cell(half, 16, text_, align="C")
    pdf.set_xy(pdf.l_margin, top + 96)
    dumps, unsafe = data.get("crash_dumps") or 0, data.get("unsafe_shutdowns") or 0
    if dumps or unsafe >= 20:
        line("توجہ: کریش ڈمپ %d، اچانک بندش %d" % (dumps, unsafe), 13, "B", "C", 9, (190, 30, 30))
    line("ونڈوز دوبارہ انسٹال کرنے سے ڈرائیو کا اپنا ریکارڈ اور بیٹری کے سائیکل نہیں مٹتے۔", 12, "", "C", 10)
    pdf.set_fill_color(255, 255, 255)
