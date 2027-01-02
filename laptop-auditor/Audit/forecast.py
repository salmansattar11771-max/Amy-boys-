#!/usr/bin/env python3
"""Sauda sheet: rough remaining-life figures and the questions to ask the seller. Rules only."""


def ssd_life(pct_used, hours):
    """Power-on hours left until rated endurance, assuming the same use. Not a failure prediction."""
    if not pct_used or not hours or pct_used >= 100:
        return None
    return int(hours * (100 - pct_used) / pct_used)


def battery_cycles_left(soh, cycles, floor=70):
    """Cycles until health reaches `floor` percent, assuming linear wear."""
    if not soh or not cycles or soh >= 100:
        return None
    return max(int(cycles * (soh - floor) / (100 - soh)), 0)


def questions(x):
    names = {n for n, s, _ in x.get("rows", []) if s in ("warn", "bad")}
    cable = any(s in ("warn", "bad") and (n.startswith("Ethernet") or (n == "Network errors" and ("[warn]" not in d or any(
        p.startswith("en") and p.endswith("[warn]") for p in d.split("; "))))) for n, s, d in x.get("rows", []))
    out = ["کیا اصل چارجر ساتھ ہے؟ میرے سامنے لگا کر چارج ہوتا دکھائیں۔", "کتنے دن کی واپسی کی ضمانت دیں گے؟"]
    if cable:
        out.append("دوسری تار لگا کر انٹرنیٹ چلا کر دکھائیں۔")
    if "Company MDM" in names or "Domain join" in names:
        out.append("کمپنی کا لاک ہٹا ہونے کا ثبوت دکھائیں۔")
    if "Windows Black Box" in names:
        out.append("پرانے ونڈوز ایرر کی وجہ بتائیں۔")
    return out


def lines(x):
    hw = x.get("hardware") or {}
    st, bat = hw.get("storage") or {}, hw.get("battery") or {}
    out = []
    left = ssd_life(st.get("pct_used"), st.get("hours"))
    if left is not None:
        out.append("ڈرائیو: لکھنے کی حد تک تقریباً %d گھنٹے باقی (موجودہ استعمال کے حساب سے)" % left)
    cyc = battery_cycles_left(bat.get("soh_pct"), bat.get("cycles"))
    if cyc is not None:
        out.append("بیٹری: ستر فیصد صحت تک تقریباً %d سائیکل باقی" % cyc)
    if out:
        out.append("یہ موٹا اندازہ ہے، ضمانت نہیں۔")
    return out
