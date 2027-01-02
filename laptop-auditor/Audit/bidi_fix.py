"""Keep numbers, units, serials and English tokens left-to-right inside Urdu text (UBA isolates)."""
import re

LRI, PDI = "\u2066", "\u2069"
ARABIC = re.compile("[\u0600-\u06ff]")
RUN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9 .,:/+\-_%°@#'*=]*[A-Za-z0-9%°])?")


def isolate(text):
    if not text or LRI in text or not ARABIC.search(text):
        return text
    return RUN.sub(lambda m: LRI + m.group(0) + PDI, text)
