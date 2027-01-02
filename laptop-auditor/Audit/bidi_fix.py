"""Keep numbers, units, serials and English phrases left-to-right inside Urdu text (UBA isolates)."""
import re

LRI, PDI = "\u2066", "\u2069"
ARABIC = re.compile("[\u0600-\u06ff]")
RUN = re.compile(r"[(\[]*[A-Za-z0-9](?:[A-Za-z0-9 .,:/+\-_%°@#'*=()\[\]]*[A-Za-z0-9%°)\]])?")
UNIT = re.compile(r"(\d(?:[\d.,]*)) (GB|MB|TB|Wh|dB|MT/s|MB/s|Mb/s|MHz|GHz|RPM)\b")


def _wrap_run(m):
    s, tail = m.group(0), ""
    # brackets that belong to the Urdu sentence stay outside the isolate
    head = ""
    while s and s[0] in "([" and s.count(s[0]) > s.count(")" if s[0] == "(" else "]"):
        head, s = head + s[0], s[1:]
    while s and s[-1] in ")]" and s.count(s[-1]) > s.count("(" if s[-1] == ")" else "["):
        s, tail = s[:-1], s[-1] + tail
    return head + LRI + s + PDI + tail if s else head + tail


def isolate(text):
    if not text or LRI in text or not ARABIC.search(text):
        return text
    return RUN.sub(_wrap_run, text)


def wrap(text, width, measure):
    """Break Urdu/English text into lines in LOGICAL order, so each line can be isolated on its own.
    A number and its unit are never split."""
    text = str(text)
    if not ARABIC.search(text):
        return text
    lines = []
    for para in UNIT.sub("\\1\x00\\2", text).split("\n"):
        line = ""
        for word in para.split(" "):
            word = word.replace("\x00", " ")
            trial = (line + " " + word) if line else word
            if line and measure(trial) > width:
                lines.append(line)
                line = word
            else:
                line = trial
        lines.append(line)
    return "\n".join(lines)
