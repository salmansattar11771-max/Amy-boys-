#!/usr/bin/env python3
"""Click-based human checks: PASS / FAIL / SKIP for each, saved as a separate PDF + JSON."""
import argparse, glob, json, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fonts  # noqa: E402

# key, what to do, action, laptop only
TESTS = [
    ("screen", "Screen: 5 rang dikhenge. Dead pixel, lakeer ya dhabba dekhein.", "screen", False),
    ("keyboard", "Keyboard: har button dabayein, naam neeche aayega.", "keys", False),
    ("touchpad", "Touchpad/Mouse: dabba me left, right click aur scroll karein.", "mouse", False),
    ("speaker", "Speaker: pehle left phir right se awaz aani chahiye.", "speaker", False),
    ("mic", "Mic: 4 second bolein, phir apni awaz sunein.", "mic", False),
    ("webcam", "Camera: 8 second ki live tasveer dekhein.", "camera", False),
    ("usb", "USB ports: har port me pendrive ya mouse laga kar dekhein.", "", False),
    ("charger", "Charger lagayein: charging shuru honi chahiye.", "power", True),
    ("body", "Body / case: dent, toot phoot ya zang to nahi?", "", False),
    ("hinge", "Hinge: dheela ya awaz to nahi?", "", True),
    ("screws", "Neeche ke screws aur seal salamat hain?", "", False),
    ("fan", "Fan ya andar se ajeeb awaz to nahi?", "", False),
]


def tests_for(mode):
    return [t for t in TESTS if not (mode == "desktop" and t[3])]


def summary(results):
    """(verdict, counts). A skipped test never counts as a pass."""
    counts = {s: sum(v == s for v in results.values()) for s in ("PASS", "FAIL", "SKIP")}
    if counts["FAIL"]:
        return "FAIL", counts
    return ("PASS" if counts["PASS"] and not counts["SKIP"] else "ADHURA"), counts


def save_report(folder, mode, results):
    os.makedirs(folder, exist_ok=True)
    verdict, counts = summary(results)
    with open(os.path.join(folder, "manual_results.json"), "w", encoding="utf-8") as fh:
        json.dump({"mode": mode, "verdict": verdict, "counts": counts, "results": results}, fh, indent=1)
    from fpdf import FPDF      # after the JSON, so answers survive a missing package
    pdf = FPDF()
    pdf.add_page()
    picked = fonts.pick()
    if picked:
        pdf.add_font("U", "", picked[0])
        pdf.set_text_shaping(True)
    font = "U" if picked else "Helvetica"

    def line(text, size):
        pdf.set_font(font, "", size)
        pdf.multi_cell(0, size * 0.9, text, new_x="LMARGIN", new_y="NEXT")

    line("GHAZI & LUQMAN - Manual Test Report (%s)" % mode, 16)
    line("Nateeja: %s   Pass %d, Fail %d, Skip %d" % (verdict, counts["PASS"], counts["FAIL"], counts["SKIP"]), 14)
    for key, text, _, _ in tests_for(mode):
        line("%s  -  %s" % (results.get(key, "SKIP"), text), 11)
    path = os.path.join(folder, "Manual_Report.pdf")
    pdf.output(path)
    return path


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


def run_gui(mode):
    """One window, one test at a time. Returns {key: PASS/FAIL/SKIP}."""
    import tkinter as tk
    tests, results, index = tests_for(mode), {}, [0]
    root = tk.Tk()
    root.title("GHAZI & LUQMAN - Manual Test")
    root.geometry("900x600")
    title = tk.Label(root, font=("DejaVu Sans", 16, "bold"), wraplength=860)
    title.pack(pady=15)
    info = tk.Label(root, font=("DejaVu Sans", 13), wraplength=860)
    info.pack()
    area = tk.Frame(root, width=600, height=200, bg="#ddd")
    area.pack(pady=10)
    pressed = []

    def colors():
        win = tk.Toplevel(root)
        win.attributes("-fullscreen", True)
        shades = ["red", "green", "blue", "white", "black"]

        def step(_=None):
            if shades:
                win.configure(bg=shades.pop(0))
            else:
                win.destroy()
        win.bind("<Button-1>", step)
        win.bind("<Key>", step)
        win.focus_force()
        step()

    def on_key(e):
        if tests[index[0]][2] == "keys":
            if e.keysym not in pressed:
                pressed.append(e.keysym)
            info.config(text="%d buttons: %s" % (len(pressed), " ".join(pressed)))

    def on_mouse(e):
        info.config(text={1: "LEFT click theek", 2: "MIDDLE click", 3: "RIGHT click theek"}.get(e.num, "SCROLL theek"))

    def action(kind):
        if kind == "screen":
            colors()
        elif kind == "speaker":
            for side in ("1", "2"):
                sh(["speaker-test", "-c2", "-s" + side, "-t", "sine", "-l1"], 8)
        elif kind == "mic":
            info.config(text="Bolein...")
            root.update()
            sh(["arecord", "-d", "4", "-f", "cd", "/tmp/mic.wav"])
            sh(["aplay", "/tmp/mic.wav"])
        elif kind == "camera":
            sh(["ffplay", "-autoexit", "-t", "8", "-f", "v4l2", "-i", "/dev/video0"], 20)
        elif kind == "power":
            info.config(text=power_text())

    start = tk.Button(root, text="TEST CHALAO", font=("DejaVu Sans", 14), takefocus=False)
    start.pack()

    def show():
        key, text, kind, _ = tests[index[0]]
        title.config(text="%d/%d  %s" % (index[0] + 1, len(tests), text))
        info.config(text="Check karke neeche PASS, FAIL ya SKIP dabayein.")
        start.config(command=lambda: action(kind), state="normal" if kind not in ("", "keys", "mouse") else "disabled")

    def answer(value):
        results[tests[index[0]][0]] = value
        index[0] += 1
        if index[0] == len(tests):
            root.destroy()
        else:
            show()

    bar = tk.Frame(root)
    bar.pack(pady=20)
    for value, color in (("PASS", "#2e7d32"), ("FAIL", "#c62828"), ("SKIP", "#777")):
        # takefocus off: Space/Enter pressed during the keyboard test must not answer it
        tk.Button(bar, text=value, bg=color, fg="white", width=10, font=("DejaVu Sans", 18, "bold"), takefocus=False,
                  command=lambda v=value: answer(v)).pack(side="left", padx=15)
    root.bind_all("<Key>", on_key)
    for seq in ("<Button-1>", "<Button-2>", "<Button-3>", "<Button-4>", "<Button-5>"):
        area.bind(seq, on_mouse)
    show()
    root.mainloop()
    for key, *_ in tests:
        results.setdefault(key, "SKIP")      # window closed early
    return results


def show_auto(folder):
    """Second window: the automatic report as a PASS / FAIL list."""
    import tkinter as tk
    rows = auto_rows(folder)
    root = tk.Tk()
    root.title("Auto test ka nateeja")
    box = tk.Listbox(root, width=100, height=30, font=("DejaVu Sans", 12))
    box.pack(fill="both", expand=True)
    for status, name in rows:
        box.insert("end", "%-10s %s" % (status, name))
        box.itemconfig("end", fg={"PASS": "green", "FAIL": "red", "TAWAJJO": "#b26a00"}.get(status, "#555"))
    tk.Button(root, text="BAND KARO", command=root.destroy, font=("DejaVu Sans", 14)).pack(pady=8)
    root.mainloop()


def auto_rows(folder):
    with open(os.path.join(folder, "report.json"), encoding="utf-8") as fh:
        report = json.load(fh)
    words = {"ok": "PASS", "bad": "FAIL", "warn": "TAWAJJO", "na": "NAHI HUA"}
    rows = [(f.get("status"), f.get("name")) for f in report.get("findings", [])]
    rows += [(s, n) for n, s, _ in (report.get("extras") or {}).get("rows", [])]
    return [(words.get(str(s).lower(), "NAHI HUA"), n) for s, n in rows]


def main(argv=None):
    ap = argparse.ArgumentParser(description="Click manual tests")
    ap.add_argument("--reports", default=os.path.join(os.path.dirname(HERE), "Reports"))
    ap.add_argument("--mode", choices=["laptop", "desktop"], default="laptop")
    ap.add_argument("--show-auto", action="store_true", help="show the newest automatic report")
    a = ap.parse_args(argv)
    if a.show_auto:
        found = sorted(glob.glob(os.path.join(a.reports, "2*", "report.json")))
        if found:
            show_auto(os.path.dirname(found[-1]))
        return 0 if found else 1
    folder = os.path.join(a.reports, "Manual_" + time.strftime("%Y%m%d_%H%M%S"))
    print("Manual report: " + save_report(folder, a.mode, run_gui(a.mode)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
