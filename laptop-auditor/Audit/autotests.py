#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
autotests.py - hardware tests that need NO person (used by: bash run.sh --auto)

  speaker + microphone  : the laptop plays a tone and listens to it with its own microphone
                          (acoustic loopback). Left and right speaker use different frequencies,
                          so one test proves: left speaker, right speaker and the microphone.
  webcam                : ffmpeg grabs a frame; the image is checked (black? blank? blurry?)
  keyboard / touchpad   : libinput lists them and what the touchpad can do (tap, 2-finger scroll)
  fingerprint reader    : looked up on the USB bus

What no software can do from inside the machine: see dead pixels on its own screen, or feel a
stiff key. Those stay in the full manual mode (bash run.sh).

  python3 autotests.py --out auto.json [--desktop]
"""
import argparse
import array
import glob
import json
import math
import os
import re
import shutil
import statistics
import struct
import subprocess
import sys
import tempfile
import wave

RATE = 16000
LEFT_HZ, RIGHT_HZ = 1000, 1600
MIN_TONE_DB = 10.0        # tone must stand out this much above the room noise


def sh(cmd, timeout=30):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout, errors="replace")
        return r.stdout or ""
    except Exception:
        return ""


# ---------------------------------------------------------------- audio
def goertzel_power(samples, freq, rate=RATE):
    """Power of one frequency inside a block of samples (Goertzel algorithm, no numpy needed)."""
    n = len(samples)
    if n == 0:
        return 0.0
    k = int(0.5 + n * freq / rate)
    w = 2.0 * math.pi * k / n
    coeff = 2.0 * math.cos(w)
    s1 = s2 = 0.0
    for x in samples:
        s0 = x + coeff * s1 - s2
        s2, s1 = s1, s0
    return (s1 * s1 + s2 * s2 - coeff * s1 * s2) / (n * n)


def tone_ratio_db(samples, freq, rate=RATE, frame_ms=100):
    """How much louder is the loudest 100 ms block at `freq` than the typical block (room noise)?
    Independent of when exactly the tone started, so it needs no timing alignment."""
    step = int(rate * frame_ms / 1000)
    powers = [goertzel_power(samples[i:i + step], freq, rate) for i in range(0, len(samples) - step + 1, step)]
    if len(powers) < 5:
        return 0.0, 0.0
    floor = max(statistics.median(powers), 1e-6)
    peak = max(powers)
    return 10.0 * math.log10(max(peak, 1e-9) / floor), peak


def rms(samples):
    return math.sqrt(sum(x * x for x in samples) / max(len(samples), 1))


def make_tone_wav(path):
    """1 s silence | 1.2 s LEFT 1 kHz | 0.5 s silence | 1.2 s RIGHT 1.6 kHz | 0.5 s silence (stereo)."""
    frames = bytearray()

    def block(seconds, left_hz=0, right_hz=0, amp=26000):
        for n in range(int(RATE * seconds)):
            lv = int(amp * math.sin(2 * math.pi * left_hz * n / RATE)) if left_hz else 0
            rv = int(amp * math.sin(2 * math.pi * right_hz * n / RATE)) if right_hz else 0
            frames.extend(struct.pack("<hh", lv, rv))

    block(1.0)
    block(1.2, left_hz=LEFT_HZ)
    block(0.5)
    block(1.2, right_hz=RIGHT_HZ)
    block(0.5)
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(bytes(frames))
    return 4.4


def read_wav_samples(path):
    try:
        with wave.open(path, "rb") as w:
            data = array.array("h")
            data.frombytes(w.readframes(w.getnframes()))
            if w.getnchannels() == 2:
                data = data[::2]
            return list(data)
    except Exception:
        return []


def set_audio_levels():
    """Unmute and raise volume (best effort: PipeWire, PulseAudio, ALSA)."""
    for cmd in ("wpctl set-mute @DEFAULT_AUDIO_SINK@ 0", "wpctl set-volume @DEFAULT_AUDIO_SINK@ 0.85",
                "wpctl set-mute @DEFAULT_AUDIO_SOURCE@ 0", "wpctl set-volume @DEFAULT_AUDIO_SOURCE@ 1.0",
                "pactl set-sink-mute @DEFAULT_SINK@ 0", "pactl set-sink-volume @DEFAULT_SINK@ 85%",
                "pactl set-source-mute @DEFAULT_SOURCE@ 0", "pactl set-source-volume @DEFAULT_SOURCE@ 100%",
                "amixer -q sset Master 85% unmute", "amixer -q sset Capture 90% cap"):
        sh(cmd, 5)


def judge_audio(samples):
    """Turn a recording into a verdict. Pure function (unit tested)."""
    out = {"left": None, "right": None, "speaker": None, "mic": None, "mic_rms": None,
           "snr_left_db": None, "snr_right_db": None, "note": ""}
    if len(samples) < RATE * 2:
        out["note"] = "recording too short"
        return out
    level = rms(samples)
    out["mic_rms"] = round(level, 1)
    left_db, left_peak = tone_ratio_db(samples, LEFT_HZ)
    right_db, right_peak = tone_ratio_db(samples, RIGHT_HZ)
    out["snr_left_db"], out["snr_right_db"] = round(left_db, 1), round(right_db, 1)
    out["left"], out["right"] = left_db >= MIN_TONE_DB, right_db >= MIN_TONE_DB
    if level < 2.0 and not (out["left"] or out["right"]):
        out["mic"] = False
        out["note"] = "microphone gives digital silence (dead, muted or not connected)"
        return out
    out["mic"] = True
    if out["left"] and out["right"]:
        out["speaker"] = True
        out["note"] = "both speakers heard by the microphone"
    elif out["left"] or out["right"]:
        out["speaker"] = False
        out["note"] = "only the %s speaker was heard" % ("left" if out["left"] else "right")
    else:
        out["speaker"] = False
        out["note"] = "no tone heard: speakers dead/muted, or the microphone is too weak"
    return out


def audio_loopback():
    if not (shutil.which("aplay") and shutil.which("arecord")):
        return {"speaker": None, "mic": None, "note": "alsa-utils missing"}
    tmp = tempfile.mkdtemp()
    tone, rec = os.path.join(tmp, "tone.wav"), os.path.join(tmp, "mic.wav")
    seconds = make_tone_wav(tone)
    set_audio_levels()
    try:
        recorder = subprocess.Popen(["arecord", "-q", "-f", "S16_LE", "-r", str(RATE), "-c", "1",
                                     "-d", str(int(seconds + 2)), rec], stderr=subprocess.DEVNULL)
        import time
        time.sleep(0.6)
        subprocess.run(["aplay", "-q", tone], timeout=30, stderr=subprocess.DEVNULL)
        recorder.wait(timeout=30)
    except Exception as exc:
        return {"speaker": None, "mic": None, "note": "audio test could not run: %s" % exc}
    return judge_audio(read_wav_samples(rec))


# --------------------------------------------------------------- webcam
def analyze_image(path):
    """Is this a real picture? (not black, not blank, not badly out of focus). Pure function."""
    from PIL import Image, ImageFilter, ImageStat
    im = Image.open(path).convert("L")
    st = ImageStat.Stat(im)
    mean, std = st.mean[0], st.stddev[0]
    sharp = ImageStat.Stat(im.filter(ImageFilter.FIND_EDGES)).var[0]
    res = {"mean": round(mean, 1), "std": round(std, 1), "sharp": round(sharp, 1)}
    if mean < 12:
        res.update(ok=False, note="picture is black (lens covered, shutter closed or camera dead)")
    elif std < 6:
        res.update(ok=False, note="picture is blank / one flat colour")
    elif mean < 60 or sharp < 60:
        res.update(ok=True, blurry=True, note="Low light / blurry: tasveer saaf nahi, khud dekhein")
    elif sharp < 15:
        res.update(ok=True, blurry=True, note="picture works but looks out of focus")
    else:
        res.update(ok=True, note="clear picture")
    return res


def webcam_auto(out_dir):
    devs = sorted(glob.glob("/dev/video*"))
    if not devs:
        return {"found": False, "ok": None, "note": "no /dev/video device"}
    if not shutil.which("ffmpeg"):
        return {"found": True, "ok": None, "note": "ffmpeg missing"}
    best = None
    for dev in devs[:6]:
        jpg = os.path.join(out_dir, "Webcam_%s.jpg" % os.path.basename(dev))
        for size in (["-video_size", "640x480"], []):
            sh("ffmpeg -y -loglevel error -f v4l2 %s -i %s -vf fps=4 -frames:v 8 -update 1 %s" % (
                " ".join(size), dev, jpg), 25)
            if os.path.exists(jpg) and os.path.getsize(jpg) > 500:
                break
        if os.path.exists(jpg) and os.path.getsize(jpg) > 500:
            try:
                r = analyze_image(jpg)
            except Exception as exc:
                r = {"ok": False, "note": "image unreadable: %s" % exc}
            r.update(found=True, device=dev, image=jpg)
            if r.get("ok"):
                return r
            best = best or r
    return best or {"found": True, "ok": False, "note": "camera node exists but gives no picture"}


# ------------------------------------------------------ keyboard/touchpad
def parse_libinput(text):
    """libinput list-devices -> counts and touchpad abilities. Pure function."""
    res = {"keyboards": 0, "touchpads": 0, "pointers": 0, "touchpad_tap": False, "touchpad_scroll2": False,
           "devices": []}
    for blk in re.split(r"\n\s*\n", text or ""):
        m = re.search(r"^Device:\s*(.+)$", blk, re.M)
        if not m:
            continue
        name = m.group(1).strip()
        caps = (re.search(r"^Capabilities:\s*(.+)$", blk, re.M) or [None, ""])[1]
        is_tp = "Tap-to-click:" in blk
        if "keyboard" in caps and not re.search(r"button|switch|hotkey|power|video bus|lid", name, re.I):
            res["keyboards"] += 1
            res["devices"].append("KB: " + name)
        if is_tp:
            res["touchpads"] += 1
            res["devices"].append("TP: " + name)
            if re.search(r"Tap-to-click:\s*(enabled|disabled)", blk):
                res["touchpad_tap"] = True
            if re.search(r"Scroll methods:.*two-finger", blk):
                res["touchpad_scroll2"] = True
        elif "pointer" in caps:
            res["pointers"] += 1
    return res


def input_devices():
    text = sh("sudo -n libinput list-devices 2>/dev/null || libinput list-devices 2>/dev/null", 15)
    if text.strip():
        return parse_libinput(text)
    # fallback without libinput
    proc = sh("cat /proc/bus/input/devices")
    return {"keyboards": len(re.findall(r'Name=".*keyboard', proc, re.I)),
            "touchpads": len(re.findall(r'Name=".*(touchpad|synaptics|elan|alps)', proc, re.I)),
            "pointers": len(re.findall(r'Name=".*mouse', proc, re.I)),
            "touchpad_tap": False, "touchpad_scroll2": False, "devices": [], "fallback": True}


def fingerprint_info():
    out = sh("lsusb")
    for line in out.splitlines():
        if re.search(r"finger|goodix|validity|synaptics.*(fp|biometric)|elan.*fp|authentec|upek|egis|focaltech", line, re.I):
            return {"found": True, "model": line.split("ID", 1)[-1].strip()}
    return {"found": False, "model": ""}


# ------------------------------------------------------------------ main
def run_all(out_dir, desktop=False):
    os.makedirs(out_dir, exist_ok=True)
    print("[auto] audio loopback (speaker + microphone) ... 6 second, room shanti me")
    audio = audio_loopback()
    print("[auto] webcam ...")
    cam = webcam_auto(out_dir)
    print("[auto] keyboard / touchpad devices ...")
    inp = input_devices()
    av = {"speaker": audio.get("speaker"), "mic": audio.get("mic"),
          "webcam": (cam.get("ok") if cam.get("found") else (None if desktop else False)),
          "fingerprint": fingerprint_info(), "auto": True, "audio": audio, "camera": cam}
    return {"av": av, "input": inp}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="auto.json")
    ap.add_argument("--img-dir", default=None, help="where to keep the webcam frame")
    ap.add_argument("--desktop", action="store_true")
    a = ap.parse_args(argv)
    data = run_all(a.img_dir or os.path.dirname(os.path.abspath(a.out)), a.desktop)
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"speaker": data["av"]["speaker"], "mic": data["av"]["mic"], "webcam": data["av"]["webcam"],
                      "keyboards": data["input"]["keyboards"], "touchpads": data["input"]["touchpads"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
