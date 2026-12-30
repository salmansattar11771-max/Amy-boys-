#!/usr/bin/env python3
"""Port errors, security locks, fraud risk, buying advice and guarded drive erase."""
import json, os, re, shutil, subprocess, time

import pro


def net_errors(stats, journal=""):
    bad = sum(int(v) for k, v in re.findall(r"^\s*([\w ]*(?:crc|frame|missed|dropped|errors)[\w ]*):\s*(\d+)", stats, re.M))
    flaps = len(re.findall(r"Link is Down", journal, re.I))
    return ("Network errors", "warn" if bad > 100 or flaps > 3 else "ok", "errors %d, link drop %d" % (bad, flaps))


def ports():
    rows, stats = [], ""
    for n in os.listdir("/sys/class/net") if os.path.isdir("/sys/class/net") else []:
        if n.startswith(("en", "eth", "wl")):
            stats += pro.cmd(["ethtool", "-S", n])[1]
    rows.append(net_errors(stats, pro.cmd(["journalctl", "-k", "-b", "--no-pager"])[1]))
    usb = pro.cmd(["lsusb", "-t"])[1]
    speeds = sorted({int(x) for x in re.findall(r"(\d+)M\b", usb)})
    rows.append(("USB speeds", "ok" if speeds else "na", ", ".join("%dM" % s for s in speeds) or "data nahi"))
    return rows


def iperf(peer):
    code, text = pro.cmd(["iperf3", "-c", peer, "-J"], 40)
    try:
        mbps = json.loads(text)["end"]["sum_received"]["bits_per_second"] / 1e6
    except (ValueError, KeyError):
        return ("iperf3 speed", "na", "test nahi hua")
    return ("iperf3 speed", "ok", "%.0f Mb/s" % mbps)


def security():
    rows = []
    tpm = os.path.exists("/sys/class/tpm/tpm0")
    rows.append(("TPM", "ok" if tpm else "warn", "mojood" if tpm else "nahi mila"))
    code, text = pro.cmd(["lsblk", "-rno", "FSTYPE"])
    locked = "BitLocker" in text
    rows.append(("BitLocker", "warn" if locked else ("ok" if code == 0 else "na"),
                 "encrypted partition: recovery key lein" if locked else "encrypted partition nahi dikhi"))
    rows.append(("BIOS password / Computrace", "na", "BIOS me ja kar Security menu khud check karein"))
    return rows


def fraud(rows, report):
    """rows = extra findings, report = main report.json."""
    score = report.get("score")
    bad = [n for n, s, _ in rows if s == "bad"]
    warn = [n for n, s, _ in rows if s == "warn"]
    verdict = str(report.get("verdict", "")).upper()
    if bad or "HARGIZ" in verdict or "REJECT" in verdict or "DONT" in verdict or (score is not None and score < 50):
        risk, advice = "High", "AVOID (Risky / Masla Hai)"
    elif warn or score is None or score < 80:
        risk, advice = "Medium", "NEGOTIATE (Price Kam Karwayein)"
    else:
        risk, advice = "Low", "BUY (Theek Hai)"
    why = (bad + warn)[:3] or ["score %s" % score]
    return [("Fraud risk", {"High": "bad", "Medium": "warn", "Low": "ok"}[risk], risk),
            ("Khareed mashwara", "ok" if risk == "Low" else "warn", advice + " | wajah: " + ", ".join(why))]


def erase_plan(info):
    """Returns the command for one lsblk device, or None if it must not be touched."""
    if pro.disk_blocked(info) or not info.get("serial"):
        return None
    path = info["path"]
    if "nvme" in path:
        return ["nvme", "format", path, "--ses=1", "--force"]
    if str(info.get("rota")) in ("0", "False"):
        return ["blkdiscard", "-f", path]
    return ["nwipe", "--autonuke", "--nogui", "--method=zero", "--verify=last", path]


def erase(dev, folder="."):
    code, text = pro.cmd(["lsblk", "-J", "-o", "PATH,TYPE,SERIAL,MODEL,SIZE,LABEL,MOUNTPOINT,ROTA", dev])
    if code != 0:
        print("Device nahi mila")
        return 1
    info = json.loads(text)["blockdevices"][0]
    plan = erase_plan(info)
    if not plan or not shutil.which(plan[0]):
        print("BLOCKED: boot/mounted disk, serial ghaib, ya tool install nahi")
        return 1
    print("%s %s serial %s\nIS DRIVE KA SARA DATA HAMESHA KE LIYE MIT JAYEGA." % (info.get("model"), info.get("size"), info["serial"]))
    if input("Serial likhein: ").strip() != info["serial"] or input("Likhein ERASE: ").strip() != "ERASE":
        print("Cancel")
        return 1
    start = time.strftime("%F %T")
    result = subprocess.call(pro.sudo(plan))
    cert = {"model": info.get("model"), "serial": info["serial"], "size": info.get("size"), "method": " ".join(plan),
            "start": start, "end": time.strftime("%F %T"), "exit_code": result,
            "note": "Tool exit code only; not independently verified. Not a certified sanitization."}
    with open(os.path.join(folder, "Erase_%s.json" % re.sub(r"\W", "_", info["serial"])), "w") as fh:
        json.dump(cert, fh, indent=1)
    return result
