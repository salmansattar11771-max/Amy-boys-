#!/usr/bin/env python3
"""Human checks (tkinter window, or ha/na in the terminal). Saves manual_checks.json in the report folder.
Only an explicit PASS is a pass: closing, Ctrl+C, EOF and empty input never pass anything."""
import argparse, glob, json, os, re, signal, subprocess, sys, time

# key, name, question, action, laptop only, major (a FAIL means: do not buy)
TESTS = [
    ("dead_pixel", "Screen dead pixel", "Rang chalayein: koi dead/stuck pixel ya dhabba to NAHI?", "screen", False, True),
    ("backlight", "Screen backlight", "Kinaron par roshni leak nahi, roshni barabar hai?", "screen", False, False),
    ("keyboard", "Keyboard", "Har button (harf, number, Space, Enter, arrows, Shift, Ctrl, Esc) chalta hai?", "keys", False, True),
    ("touchpad", "Touchpad/Mouse", "Cursor, left/right click, tap aur do ungli scroll theek hain?", "mouse", False, False),
    ("usb_a", "USB-A ports", "Har USB-A port me pendrive chalti hai? (port nahi to SKIP)", "", False, False),
    ("usb_c", "USB-C port", "USB-C port chalta hai? (port nahi to SKIP)", "", False, False),
    ("hdmi", "HDMI port", "HDMI se screen chalti hai? (test na ho sake to SKIP)", "", False, False),
    ("audio_jack", "Audio jack", "Headphone jack se awaz aati hai?", "speaker", False, False),
    ("ethernet", "LAN port", "LAN cable laga kar light/internet aata hai? (port ya cable nahi to SKIP)", "", False, False),
    ("sd_card", "SD card slot", "SD card parha jata hai? (slot ya card nahi to SKIP)", "", False, False),
    ("speaker", "Speaker", "Left aur right dono saaf bajte hain, phata hua nahi?", "speaker", False, False),
    ("mic", "Mic", "4 second bolein: apni awaz saaf sunayi di?", "mic", False, False),
    ("webcam", "Camera", "Camera ki tasveer saaf hai?", "camera", False, False),
    ("charger", "Charger/Charging", "Charger lagayein: charging shuru hui, wire/pin theek hai?", "power", True, True),
    ("body", "Body/Case", "Dent, toot phoot ya zang NAHI hai?", "", False, False),
    ("hinge", "Hinge", "Hinge tight hai, awaz nahi karta?", "", True, True),
    ("screws", "Screws/Seal", "Neeche ke screws aur seal salamat hain?", "", False, False),
    ("fan", "Fan/Awaz", "Andar se ajeeb awaz NAHI? (fanless machine me bhi PASS)", "", False, False),
    ("serial_sticker", "Serial sticker", "Neeche sticker ka serial BIOS serial se milta hai? (note me serial likhein)", "", False, True),
    ("mdm", "Company lock (MDM)", "Koi company login/lock screen NAHI aati? (check nahi kiya to SKIP)", "", False, True),
    ("computrace", "Computrace/Absolute", "BIOS > Security me haalat chunein", "computrace", True, True),
]
FILE = "manual_checks.json"
COMPUTRACE = (("Permanently Disabled", "PASS"), ("Disabled", "PASS"), ("Enabled", "FAIL"), ("Not Checked", "SKIPPED_BY_USER"))
PORTS = {"hdmi": ("sys/class/drm/card*-HDMI*", "sys/class/drm/card*-DP-*"), "ethernet": ("sys/class/net/en*", "sys/class/net/eth*")}
YES, NO, SKIP = ("ha", "haa", "haan", "han", "yes", "y"), ("na", "nahi", "nahin", "no", "n"), ("", "s", "skip")


def tests_for(mode):
    return [t for t in TESTS if not (mode == "desktop" and t[4])]


def absent_ports(root="/"):
    """Only ports the kernel can reliably rule out. USB-A/C, jack and SD are left to the person."""
    if not os.path.isdir(os.path.join(root, "sys/class/drm")) or not os.path.isdir(os.path.join(root, "sys/class/net")):
        return []
    return [k for k, pats in PORTS.items() if not any(glob.glob(os.path.join(root, p)) for p in pats)]


def context(folder, root="/"):
    """Hints shown next to a question, taken from the automatic phase."""
    try:
        with open(os.path.join(folder, "Raw_Data.json"), encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        raw = {}
    hint = {"speaker": "Internal SPI fingerprint sensor ho to software se nazar nahi aata."}
    serial = re.search(r"Serial Number:\s*(\S+)", raw.get("dmi_system", ""))
    if serial:
        hint["serial_sticker"] = serial.group(1)
    if re.search(r"i\d-\d{1,2}Y\d\d", raw.get("cpuinfo_model", "")):
        hint["fan"] = "Y-series CPU: aam tor par fanless."
    for path in glob.glob(os.path.join(root, "sys/class/net/en*/carrier")):
        try:
            with open(path) as fh:
                up = fh.read().strip() == "1"
        except OSError:
            up = False
        if not up:
            hint["ethernet"] = "Ethernet cable not plugged in: LAN cable lagayein."
    return hint


def check_serial_note(status, note, bios):
    """A typed sticker serial that differs from the BIOS serial is a FAIL, whatever button was pressed."""
    norm = lambda s: re.sub(r"[^A-Z0-9]", "", s.upper())
    if bios and status == "PASS" and norm(note) and norm(note) != norm(bios):
        return "FAIL"
    return status


def parse_answer(text):
    """PASS / FAIL / SKIPPED_BY_USER, or None for invalid input."""
    t = text.strip().lower()
    return "PASS" if t in YES else "FAIL" if t in NO else "SKIPPED_BY_USER" if t in SKIP else None


class Session:
    def __init__(self, folder, mode="laptop"):
        self.folder, self.mode, self.interrupted, self.items = folder, mode, False, {}
        self.hint = context(folder)
        for key, name, _q, _a, _l, major in tests_for(mode):
            self.items[key] = {"name": name, "status": "NOT_TESTED", "note": "", "time": "", "major": major}
        for key in absent_ports():
            self.items[key].update(status="NOT_PRESENT", note="N/A - Not Present")
        self.save()

    def question(self, key, text):
        if key == "serial_sticker" and key in self.hint:
            return "%s (BIOS serial: %s). Note me sticker wala serial likhein." % (text, self.hint[key])
        return text + (" " + self.hint[key] if key in self.hint else "")

    def record(self, key, status, note=""):
        if status not in ("PASS", "FAIL", "SKIPPED_BY_USER", "NOT_TESTED", "NOT_PRESENT"):
            raise ValueError(status)
        if key == "serial_sticker":
            status = check_serial_note(status, note, self.hint.get(key))
        self.items[key].update(status=status, note=note.strip()[:200], time=time.strftime("%Y-%m-%d %H:%M:%S"))
        self.save()

    def counts(self):
        v = [i["status"] for i in self.items.values() if i["status"] != "NOT_PRESENT"]
        p, f = v.count("PASS"), v.count("FAIL")
        return {"total": len(v), "done": p + f, "pass": p, "fail": f, "skipped": len(v) - p - f}

    def tally(self):
        c = self.counts()
        return "Manual: %(done)d/%(total)d | PASS: %(pass)d | FAIL: %(fail)d | SKIPPED/NOT_TESTED: %(skipped)d" % c

    def save(self):
        os.makedirs(self.folder, exist_ok=True)
        data = {"mode": self.mode, "interrupted": self.interrupted, "counts": self.counts(), "items": self.items}
        with open(os.path.join(self.folder, FILE), "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)


def run_cli(s, ask=input, out=print):
    try:
        for key, name, question, action, _l, _m in tests_for(s.mode):
            if s.items[key]["status"] == "NOT_PRESENT":
                out("%s: N/A - Not Present" % name)
                continue
            question = s.question(key, question)
            if action == "computrace":
                menu = " ".join("%d=%s" % (n, c[0]) for n, c in enumerate(COMPUTRACE, 1))
                while True:
                    pick = ask("%s: %s [%s] " % (name, question, menu)).strip()
                    if pick in ("", "1", "2", "3", "4"):
                        break
                    out("1, 2, 3 ya 4 likhein.")
                label, status = COMPUTRACE[int(pick or 4) - 1]
                note = label + (": " + ask("Kharabi mukhtasir likhein: ") if status == "FAIL" else "")
                s.record(key, status, note)
                out(s.tally())
                continue
            if action and action not in ("keys", "mouse") and action in ACTIONS:
                ACTIONS[action](out)
            while True:
                status = parse_answer(ask("%s: %s [ha/na/skip] " % (name, question)))
                if status:
                    break
                out("Sirf ha, na ya skip likhein.")
            note = ask("Sticker par serial likhein (Enter = skip): ") if key == "serial_sticker" else ""
            if status == "FAIL":
                note = (note + " " + ask("Kharabi mukhtasir likhein: ")).strip()
            s.record(key, status, note)
            out(s.tally())
    except (EOFError, KeyboardInterrupt):
        s.interrupted = True
        s.save()
        out("\nManual test ruk gaya: baqi cheezein NOT_TESTED.")
    return s


def sh(args, timeout=30):
    try:
        subprocess.run(args, timeout=timeout, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        pass


def power_text(root="/sys/class/power_supply"):
    for path in glob.glob(os.path.join(root, "*", "online")):
        with open(path) as fh:
            if fh.read().strip() == "1":
                return "Charger: CONNECTED"
    return "Charger: NAHI lag raha"


def _speaker(out):
    for side in ("1", "2"):
        sh(["speaker-test", "-c2", "-s" + side, "-t", "sine", "-l1"], 8)


def _mic(out):
    out("Bolein (4 second)...")
    sh(["arecord", "-d", "4", "-f", "cd", "/tmp/mic.wav"])
    sh(["aplay", "/tmp/mic.wav"])


ACTIONS = {"speaker": _speaker, "mic": _mic, "power": lambda out: out(power_text()),
           "camera": lambda out: sh(["ffplay", "-autoexit", "-t", "8", "-f", "v4l2", "-i", "/dev/video0"], 20)}


def run_gui(s):
    import tkinter as tk
    from tkinter import simpledialog
    root = tk.Tk()          # raises TclError without a display; the caller falls back to the terminal
    root.title("GHAZI & LUQMAN - Manual Test")
    root.geometry("900x640")
    tests, index, pressed = tests_for(s.mode), [0], []
    head = tk.Label(root, font=("DejaVu Sans", 12))
    head.pack(pady=4)
    title = tk.Label(root, font=("DejaVu Sans", 15, "bold"), wraplength=860)
    title.pack(pady=8)
    info = tk.Label(root, font=("DejaVu Sans", 12), wraplength=860)
    info.pack()
    area = tk.Frame(root, width=600, height=140, bg="#ddd")
    area.pack(pady=6)
    start = tk.Button(root, text="TEST CHALAO", font=("DejaVu Sans", 14), takefocus=False)
    start.pack()
    tk.Label(root, text="Note (kharabi / serial):").pack()
    note = tk.Entry(root, width=70)
    note.pack()
    typing = tk.Entry(root, width=70, bg="#fff8dc")       # keyboard test only; never saved
    choice = tk.StringVar(value="Not Checked")
    picks = tk.Frame(root)
    for label, _status in COMPUTRACE:
        tk.Radiobutton(picks, text=label, value=label, variable=choice, takefocus=False).pack(side="left")
    shot = tk.Label(root)

    def colors():
        win = tk.Toplevel(root)
        win.attributes("-fullscreen", True)
        shades, pos, paused = ["black", "white", "red", "green", "blue"], [-1], [False]

        def step(_=None):
            if not win.winfo_exists():
                return
            pos[0] += 1
            if pos[0] >= len(shades):
                win.destroy()
            else:
                win.configure(bg=shades[pos[0]])

        def tick():
            if win.winfo_exists():
                if not paused[0]:
                    step()
                if win.winfo_exists():
                    win.after(3000, tick)
        win.bind("<Button-1>", step)
        win.bind("<space>", lambda _: paused.__setitem__(0, not paused[0]))
        win.bind("<Escape>", lambda _: win.destroy())
        win.focus_force()
        tick()

    def preview():
        found = sorted(glob.glob(os.path.join(s.folder, "Webcam_*.jpg")))
        if not found:
            return
        try:
            from PIL import Image, ImageTk
            img = Image.open(found[0])
            img.thumbnail((200, 150))
            shot.image = ImageTk.PhotoImage(img, master=root)
            shot.config(image=shot.image)
            shot.pack()
        except (ImportError, OSError) as exc:
            info.config(text="Tasveer nahi khuli: %s" % exc)

    def action():
        kind = tests[index[0]][3]
        if kind == "screen":
            colors()
        elif kind in ACTIONS:
            root.update()
            ACTIONS[kind](lambda t: (info.config(text=t), root.update()))
            if kind == "camera":
                preview()

    def on_key(e):
        if tests[index[0]][3] == "keys" and e.widget is not note:
            if e.keysym not in pressed:
                pressed.append(e.keysym)
            info.config(text="%d buttons: %s" % (len(pressed), " ".join(pressed)))

    def on_mouse(e):
        info.config(text={1: "LEFT click theek", 2: "MIDDLE click", 3: "RIGHT click theek"}.get(e.num, "SCROLL theek"))

    def show():
        key, name, question, kind = tests[index[0]][:4]
        while index[0] < len(tests) and s.items[key]["status"] == "NOT_PRESENT":
            index[0] += 1
            key, name, question, kind = tests[index[0]][:4]
        head.config(text=s.tally())
        question = s.question(key, question)
        title.config(text="%d/%d  %s: %s" % (index[0] + 1, len(tests), name, question))
        info.config(text="PASS, FAIL ya SKIP dabayein.")
        note.delete(0, "end")
        for widget in (typing, picks, shot):
            widget.pack_forget()
        typing.delete(0, "end")
        if kind == "keys":
            typing.pack(before=start)
        if kind == "computrace":
            choice.set("Not Checked")
            picks.pack(before=start)
        root.focus_set()
        start.config(command=action, state="normal" if kind not in ("", "keys", "mouse", "computrace") else "disabled")
        if kind == "keys":
            typing.focus_set()

    def answer(value):
        text = note.get()
        if tests[index[0]][3] == "computrace" and value != "SKIPPED_BY_USER":
            value = dict(COMPUTRACE)[choice.get()]      # the selector decides
            text = (choice.get() + " " + text).strip()
        if value == "FAIL" and not text.strip():
            text = simpledialog.askstring("FAIL", "Kharabi mukhtasir likhein:", parent=root) or ""
        s.record(tests[index[0]][0], value, text)
        index[0] += 1
        if index[0] == len(tests):
            root.destroy()
        else:
            show()

    def stop(*_):
        s.interrupted = True
        s.save()
        root.destroy()

    bar = tk.Frame(root)
    bar.pack(pady=12)
    for label, value, color in (("PASS", "PASS", "#2e7d32"), ("FAIL", "FAIL", "#c62828"), ("SKIP", "SKIPPED_BY_USER", "#777")):
        tk.Button(bar, text=label, bg=color, fg="white", width=10, font=("DejaVu Sans", 18, "bold"), takefocus=False,
                  command=lambda v=value: answer(v)).pack(side="left", padx=15)
    root.bind_all("<Key>", on_key)
    for seq in ("<Button-1>", "<Button-2>", "<Button-3>", "<Button-4>", "<Button-5>"):
        area.bind(seq, on_mouse)
    root.protocol("WM_DELETE_WINDOW", stop)
    old = signal.signal(signal.SIGINT, stop)

    def poll():             # lets Python see Ctrl+C while Tk is waiting
        root.after(300, poll)
    poll()
    show()
    root.mainloop()
    signal.signal(signal.SIGINT, old)
    return s


def main(argv=None):
    ap = argparse.ArgumentParser(description="Manual hardware checks")
    ap.add_argument("--folder", required=True, help="report folder of this audit")
    ap.add_argument("--mode", choices=["laptop", "desktop"], default="laptop")
    ap.add_argument("--cli", action="store_true")
    ap.add_argument("--skip", action="store_true", help="record everything as NOT_TESTED")
    a = ap.parse_args(argv)
    s = Session(a.folder, a.mode)
    if a.skip:
        print("WARNING: manual test nahi hua, audit ADHURA hai.")
    else:
        gui = False
        if not a.cli and os.environ.get("DISPLAY"):
            try:
                run_gui(s)
                gui = True
            except Exception as exc:    # no tkinter / no display: say why, then use the terminal
                print("Manual window nahi khuli (%s), terminal me puchte hain." % exc)
        if not gui:
            run_cli(s)
    print(s.tally())
    return 0


if __name__ == "__main__":
    sys.exit(main())
