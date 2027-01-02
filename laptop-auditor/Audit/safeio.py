"""Durable writes (temp file, fsync, rename) and Windows product key masking."""
import os
import re

KEY = re.compile(r"\b(?:[A-Z0-9]{5}-){4}([A-Z0-9]{5})\b")


def redact(text):
    return KEY.sub(r"*****-*****-*****-*****-\1", text)


def write(path, text):
    """Never leaves a half-written or silently empty file on a USB stick."""
    text = redact(text) if text else "EMPTY: tool ne koi output nahi diya\n"
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
