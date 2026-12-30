#!/usr/bin/env python3
"""Nastaliq font choice. Jameel Noori is proprietary, so it is never shipped: copy your own into Audit/fonts/."""
import glob, os

HERE = os.path.dirname(os.path.abspath(__file__))
NOTO = "/usr/share/fonts/truetype/noto/NotoNastaliqUrdu-%s.ttf"


def pick(folder=os.path.join(HERE, "fonts"), noto=NOTO):
    """(regular, heading_font, name) or None."""
    local = sorted(p for p in glob.glob(os.path.join(folder, "*")) if "jameel" in os.path.basename(p).lower()
                   and p.lower().endswith(".ttf"))
    kasheeda = [p for p in local if "kash" in os.path.basename(p).lower()]
    plain = [p for p in local if p not in kasheeda] or kasheeda
    if plain:
        return plain[0], (kasheeda or plain)[0], "Jameel Noori Nastaleeq"
    if os.path.exists(noto % "Regular"):
        bold = noto % "Bold" if os.path.exists(noto % "Bold") else noto % "Regular"
        return noto % "Regular", bold, "Noto Nastaliq Urdu"
    return None
