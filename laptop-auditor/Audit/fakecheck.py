#!/usr/bin/env python3
"""Fake-capacity check. Default: f3write/f3read on free space only. Destructive probe needs YES WIPE."""
import argparse, glob, json, os, re, shutil, subprocess, sys

import more
import pro


def refuse_mount(path):
    if not os.path.isdir(path) or os.path.realpath(path) == "/":
        return "USB/SD ka mount folder dein"
    if os.path.isdir(os.path.join(path, "Windows")):
        return "Windows wali drive par likhna mana hai"
    if glob.glob(os.path.join(path, "*.h2w")):
        return "pehle se .h2w files hain; unhein khud dekhein"
    return None


def read_result(code, text):
    bad = sum(int(n) for n in re.findall(r"(?:Data LOST|Corrupted|Slightly changed|Overwritten):.*?\((\d+) sectors\)", text))
    if "Data OK:" not in text:
        return "na", "nateeja nahi mila"
    return ("bad", "%d sectors kharab: nakli capacity ya kharab drive" % bad) if bad else ("ok", "free space theek parha gaya")


def free_space_test(path):
    why = refuse_mount(path)
    if why or not shutil.which("f3write"):
        print("Nahi chala: %s" % (why or "f3 install nahi"))
        return 1
    try:
        if subprocess.call(["f3write", path]) != 0:
            return 1
        code, text = pro.cmd(["f3read", path], 24 * 3600)
        status, detail = read_result(code, text)
        print(text, "\n%s: %s" % (status.upper(), detail))
        return 0 if status == "ok" else 1
    finally:      # only the files f3write made (none existed before)
        for f in glob.glob(os.path.join(path, "*.h2w")):
            os.remove(f)


def destructive(dev, ask=input):
    code, text = pro.cmd(["lsblk", "-J", "-o", "PATH,TYPE,SERIAL,MODEL,SIZE,LABEL,MOUNTPOINT,TRAN", dev])
    if code != 0:
        print("Device nahi mila")
        return 1
    info = json.loads(text)["blockdevices"][0]
    if info.get("tran") != "usb" or pro.disk_blocked(info):
        print("BLOCKED: sirf alag, unmounted USB drive. Internal, Ventoy aur boot drive mana hain.")
        return 1
    print("%s %s\nSARA DATA MIT JAYEGA." % (info.get("model"), info.get("size")))
    if ask("Likhein YES WIPE: ").strip() != "YES WIPE":
        print("Cancel")
        return 1
    return subprocess.call(pro.sudo(["f3probe", "--destructive", "--time-ops", dev]))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Fake USB/SSD check")
    ap.add_argument("target", help="mount folder, or /dev/sdX with --destructive-fake-check")
    ap.add_argument("--destructive-fake-check", action="store_true")
    a = ap.parse_args(argv)
    return destructive(a.target) if a.destructive_fake_check else free_space_test(a.target)


if __name__ == "__main__":
    sys.exit(main())
