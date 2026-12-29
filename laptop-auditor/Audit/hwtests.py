#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
hwtests.py - the interactive tests that need a person (called by run.sh)

  python3 hwtests.py screen   --out screen.json     5 full-screen colors, 3 s each
  python3 hwtests.py keyboard --out keyboard.json   key map + trackpad test
  python3 hwtests.py av       --out av.json         speaker, mic, webcam, fingerprint
  python3 hwtests.py usb      --out usb.json        every USB port: detected? USB2 or USB3? read speed
  python3 hwtests.py photo SRC DEST                 copy a photo as a JPEG (rotation fixed)
"""
import argparse
import array
import glob
import json
import math
import os
import re
import struct
import subprocess
import sys
import tempfile
import wave


def ask_yn(question):
    """Ask a Haan/Nahi question in the terminal. Returns True for Haan."""
    while True:
        try:
            a = input(question + " (h = Haan / n = Nahi): ").strip().lower()
        except EOFError:
            return False
        if a in ("h", "haan", "han", "y", "yes", "ہاں"):
            return True
        if a in ("n", "nahi", "nahin", "no", "نہیں"):
            return False


def save(data, path):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------- screen
def screen_test(out):
    import tkinter as tk
    colors = [("white", "#FFFFFF"), ("black", "#000000"), ("red", "#FF0000"), ("green", "#00FF00"), ("blue", "#0000FF")]
    root = tk.Tk()
    root.attributes("-fullscreen", True)
    root.config(cursor="none")
    label = tk.Label(root, text="", font=("DejaVu Sans", 14))
    label.place(x=10, y=10)
    state = {"i": 0, "job": None}

    def show():
        i = state["i"]
        if i >= len(colors):
            root.destroy()
            return
        name, hexv = colors[i]
        root.configure(bg=hexv)
        label.configure(text="%s  (skip: Esc)" % name.upper() if i == 0 else "", bg=hexv,
                        fg="#888888" if name in ("white", "black") else "#FFFFFF")
        state["i"] += 1
        state["job"] = root.after(3000, show)

    root.bind("<Escape>", lambda e: root.destroy())
    show()
    root.mainloop()
    print("\nDekhen: koi dead pixel (chhota kala/rangeen nuqta), lakeer ya dhabba nazar aaya?")
    defects = ask_yn("Screen me koi kharabi dekhi?")
    save({"screen": {"defects": defects}}, out)


# -------------------------------------------------------------- keyboard
KEY_ROWS = [
    [("Esc", "Escape"), ("F1", "F1"), ("F2", "F2"), ("F3", "F3"), ("F4", "F4"), ("F5", "F5"), ("F6", "F6"),
     ("F7", "F7"), ("F8", "F8"), ("F9", "F9"), ("F10", "F10"), ("F11", "F11"), ("F12", "F12"), ("Del", "Delete")],
    [("`", "grave"), ("1", "1"), ("2", "2"), ("3", "3"), ("4", "4"), ("5", "5"), ("6", "6"), ("7", "7"), ("8", "8"),
     ("9", "9"), ("0", "0"), ("-", "minus"), ("=", "equal"), ("Back", "BackSpace")],
    [("Tab", "Tab"), ("Q", "q"), ("W", "w"), ("E", "e"), ("R", "r"), ("T", "t"), ("Y", "y"), ("U", "u"), ("I", "i"),
     ("O", "o"), ("P", "p"), ("[", "bracketleft"), ("]", "bracketright"), ("\\", "backslash")],
    [("Caps", "Caps_Lock"), ("A", "a"), ("S", "s"), ("D", "d"), ("F", "f"), ("G", "g"), ("H", "h"), ("J", "j"),
     ("K", "k"), ("L", "l"), (";", "semicolon"), ("'", "apostrophe"), ("Enter", "Return")],
    [("Shift", "Shift_L"), ("Z", "z"), ("X", "x"), ("C", "c"), ("V", "v"), ("B", "b"), ("N", "n"), ("M", "m"),
     (",", "comma"), (".", "period"), ("/", "slash"), ("Shift", "Shift_R")],
    [("Ctrl", "Control_L"), ("Alt", "Alt_L"), ("Space", "space"), ("Alt", "Alt_R"), ("Ctrl", "Control_R"),
     ("←", "Left"), ("↑", "Up"), ("↓", "Down"), ("→", "Right")],
]


def keyboard_test(out, trackpad=True):
    import tkinter as tk
    root = tk.Tk()
    root.title("Keyboard + Trackpad Test")
    root.geometry("1000x620")
    tk.Label(root, text="Har key dabayen: dabne wali key HARI ho jayegi", font=("DejaVu Sans", 12)).pack(pady=6)
    frame = tk.Frame(root)
    frame.pack()
    widgets, pressed = {}, set()
    for r, row in enumerate(KEY_ROWS):
        for c, (label, sym) in enumerate(row):
            w = 7 if len(label) > 2 else 4
            b = tk.Label(frame, text=label, width=w, height=2, relief="raised", bg="#dddddd", font=("DejaVu Sans", 9))
            b.grid(row=r, column=c, padx=2, pady=2)
            widgets.setdefault(sym.lower(), []).append((label, b))
    tp = {"scroll": False, "middle_click": False, "left": False, "right": False}
    status = tk.Label(root, text="", font=("DejaVu Sans", 11))
    status.pack()
    pad, items = None, {}
    if trackpad:                      # desktops have no trackpad: skip this area
        pad = tk.Canvas(root, width=520, height=170, bg="#f4f4f4", highlightthickness=2, highlightbackground="#888")
        pad.pack(pady=10)
        pad.create_text(260, 20, text="TRACKPAD: 2 ungli se scroll, 3 ungli se tap, 1/2 ungli se click",
                        font=("DejaVu Sans", 10))
        items = {k: pad.create_text(260, 55 + 28 * i, text="○ " + k, font=("DejaVu Sans", 11), fill="#888")
                 for i, k in enumerate(["2-finger scroll", "3-finger tap (middle click)", "left click", "right click"])}

    def mark(flag, name):
        tp[flag] = True
        pad.itemconfig(items[name], text="● " + name, fill="#008000")

    def on_key(e):
        sym = e.keysym.lower()
        if sym == "iso_level3_shift":
            sym = "alt_r"
        pressed.add(sym)
        for _label, b in widgets.get(sym, []):
            b.config(bg="#4caf50")
        status.config(text="Last key: %s" % e.keysym)

    root.bind("<KeyPress>", on_key)
    if pad is not None:
        pad.bind("<Button-4>", lambda e: mark("scroll", "2-finger scroll"))
        pad.bind("<Button-5>", lambda e: mark("scroll", "2-finger scroll"))
        pad.bind("<MouseWheel>", lambda e: mark("scroll", "2-finger scroll"))
        pad.bind("<Button-2>", lambda e: mark("middle_click", "3-finger tap (middle click)"))
        pad.bind("<Button-1>", lambda e: mark("left", "left click"))
        pad.bind("<Button-3>", lambda e: mark("right", "right click"))
    tk.Button(root, text="Khatam karen (Finish)", command=root.destroy, font=("DejaVu Sans", 12)).pack(pady=6)
    root.after(300000, root.destroy)  # safety: closes by itself after 5 minutes
    root.focus_force()
    root.mainloop()
    missing = []
    for sym, lst in widgets.items():
        if sym not in pressed:
            missing += [lab for lab, _b in lst]
    save({"keyboard": {"missing_keys": missing, "scroll": tp["scroll"], "middle_click": tp["middle_click"],
                       "left": tp["left"], "right": tp["right"]}}, out)


# -------------------------------------------------------------------- av
def make_beep(path):
    """Left speaker 0.8 s, then right speaker 0.8 s (1 kHz sine)."""
    rate = 44100
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = bytearray()
        for ch in (0, 1):
            for n in range(int(rate * 0.8)):
                v = int(12000 * math.sin(2 * math.pi * 1000 * n / rate))
                frames += struct.pack("<hh", v if ch == 0 else 0, v if ch == 1 else 0)
        w.writeframes(bytes(frames))


def wav_rms(path):
    try:
        with wave.open(path, "rb") as w:
            data = array.array("h", w.readframes(w.getnframes()))
        return math.sqrt(sum(x * x for x in data) / max(len(data), 1))
    except Exception:
        return 0.0


def fingerprint_info():
    out = subprocess.run("lsusb", shell=True, capture_output=True, text=True).stdout
    for line in out.splitlines():
        if re.search(r"finger|goodix|validity|synaptics.*(fp|biometric)|elan.*fp|authentec|upek|egis|focaltech", line, re.I):
            return {"found": True, "model": line.split("ID", 1)[-1].strip()}
    return {"found": False, "model": ""}


def av_test(out, desktop=False):
    res = {}
    tmp = tempfile.mkdtemp()
    # speaker
    print("\n[1/4] SPEAKER TEST: pehle bayan phir dayan speaker bajega")
    beep = os.path.join(tmp, "beep.wav")
    make_beep(beep)
    subprocess.run(["aplay", "-q", beep])
    res["speaker"] = ask_yn("Dono taraf se (bayan phir dayan) awaz aayi?")
    # mic
    print("\n[2/4] MIC TEST: 3 second kuch bolen ...")
    rec = os.path.join(tmp, "mic.wav")
    subprocess.run(["arecord", "-q", "-d", "3", "-f", "cd", "-t", "wav", rec])
    rms = wav_rms(rec)
    print("Recording ka level: %.0f" % rms)
    subprocess.run(["aplay", "-q", rec])
    res["mic"] = ask_yn("Apni awaz saaf sunai di?") and rms > 50
    # webcam
    print("\n[3/4] WEBCAM: 5 second preview")
    cams = sorted(glob.glob("/dev/video*"))
    if not cams:
        print("Koi camera device nahi mili")
        res["webcam"] = None if desktop else False     # many desktops simply have no webcam
    else:
        shown = False
        for cam in cams[:2]:
            r = subprocess.run(["ffplay", "-loglevel", "quiet", "-f", "v4l2", "-video_size", "640x480", "-t", "5",
                                "-autoexit", cam])
            if r.returncode == 0:
                shown = True
                break
        res["webcam"] = shown and ask_yn("Tasveer saaf nazar aayi?")
    # fingerprint
    print("\n[4/4] FINGERPRINT SENSOR")
    fp = fingerprint_info()
    print("Mila: %s" % fp["model"] if fp["found"] else
          "USB par sensor nahi mila (agar laptop me hai to shayad internal bus par ho)")
    res["fingerprint"] = fp
    save({"av": res}, out)


# -------------------------------------------------------------------- usb
def usb_disks():
    """Names of USB storage disks currently attached (e.g. {'sda', 'sdb'})."""
    out = subprocess.run("lsblk -dn -P -o NAME,TYPE,TRAN", shell=True, capture_output=True, text=True).stdout
    names = set()
    for line in out.splitlines():
        f = dict(re.findall(r'(\w+)="([^"]*)"', line))
        if f.get("TYPE") == "disk" and f.get("TRAN") == "usb":
            names.add(f["NAME"])
    return names


def usb_speed(name):
    """Link speed in Mbit/s (480 / 5000 / 10000) of the USB device behind /dev/<name>."""
    path = os.path.realpath("/sys/block/%s/device" % name)
    while path and path != "/":
        sp = os.path.join(path, "speed")
        if os.path.exists(sp) and os.path.exists(os.path.join(path, "idVendor")):
            try:
                return int(float(open(sp).read().strip()))
            except (OSError, ValueError):
                return None
        path = os.path.dirname(path)
    return None


def wait_for(cond, seconds):
    import time
    end = time.time() + seconds
    while time.time() < end:
        r = cond()
        if r:
            return r
        time.sleep(0.5)
    return None


def usb_test(out):
    print("\nUSB PORTS KA ASLI TEST: har port me doosri pendrive (behtar hai USB 3.0 wali) lagayen.")
    print("(Ventoy wali USB apni jagah lagi rehne den.)")
    try:
        n = int(input("Laptop/PC me kitni USB ports hain jo aap test karna chahte hain? (0 = skip): ").strip() or 0)
    except ValueError:
        n = 0
    if n <= 0:
        save({"usb": None}, out)
        return
    stick3 = ask_yn("Kya ye doosri pendrive USB 3.0 (neeli / SS likha hua) hai?")
    ports = []
    for i in range(1, n + 1):
        base = usb_disks()
        input("Port %d me pendrive lagayen, phir Enter dabayen ..." % i)
        new = wait_for(lambda: usb_disks() - base, 15)
        if not new:
            print("  -> port %d: koi pendrive nahi mili" % i)
            ports.append({"n": i, "found": False})
            continue
        name = sorted(new)[0]
        speed = usb_speed(name)
        mbps = None
        r = subprocess.run("sudo dd if=/dev/%s of=/dev/null bs=1M count=64 iflag=direct 2>&1" % name, shell=True,
                           capture_output=True, text=True).stdout
        m = re.search(r"([\d.,]+)\s*(MB|GB)/s", r)
        if m:
            mbps = float(m.group(1).replace(",", ".")) * (1000 if m.group(2) == "GB" else 1)
        print("  -> port %d: %s Mbit/s link, read %s MB/s" % (i, speed, mbps and round(mbps)))
        ports.append({"n": i, "found": True, "speed": speed, "read_mbps": mbps})
        print("  pendrive nikal den ...")
        wait_for(lambda: not (usb_disks() - base), 30)
    save({"usb": {"ports": ports, "stick_usb3": stick3}}, out)


# ------------------------------------------------------------------ photo
def photo(src, dest):
    from PIL import Image, ImageOps
    img = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    img.thumbnail((2400, 2400))
    img.save(dest, "JPEG", quality=88)
    print("saved", dest)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["screen", "keyboard", "av", "usb", "photo"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--out")
    ap.add_argument("--desktop", action="store_true", help="desktop: no trackpad, webcam optional")
    a = ap.parse_args(argv)
    if a.what == "photo":
        photo(a.args[0], a.args[1])
    else:
        out = a.out or a.what + ".json"
        if a.what == "keyboard":
            keyboard_test(out, trackpad=not a.desktop)
        elif a.what == "av":
            av_test(out, desktop=a.desktop)
        elif a.what == "usb":
            usb_test(out)
        else:
            screen_test(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
