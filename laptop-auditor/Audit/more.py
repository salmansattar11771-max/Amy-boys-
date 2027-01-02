#!/usr/bin/env python3
"""Port errors, security locks, fraud risk, buying advice and guarded drive erase."""
import json, os, re, shutil, subprocess, time

import batch2
import pro


def net_errors(stats, journal=""):
    bad = sum(int(v) for k, v in re.findall(r"^\s*([\w ]*(?:crc|frame|missed|dropped|errors)[\w ]*):\s*(\d+)", stats, re.M))
    flaps = len(re.findall(r"Link is Down", journal, re.I))
    return ("Network errors", "warn" if bad > 100 or flaps > 3 else "ok", "errors %d, link drop %d" % (bad, flaps))


def carrier(name, root="/sys/class/net"):
    try:
        with open(os.path.join(root, name, "carrier")) as fh:
            return fh.read().strip() == "1"
    except OSError:
        return False


def net_by_interface(stats, journal=""):
    """stats = {interface: (ethtool -S text, carrier)}. Names the interface that had the errors / link drops."""
    status, parts = "ok", []
    for name, (text, up) in stats.items():
        own = "\n".join(l for l in journal.splitlines() if re.search(r"\b%s\b" % re.escape(name), l))
        _, st, detail = net_errors(text, own)
        status = "warn" if st == "warn" else status
        parts.append("%s: %s%s%s" % (name, detail, "" if up else " (cable/link nahi)", " [warn]" if st == "warn" else ""))
    return ("Network errors", status if parts else "ok", "; ".join(parts) or "interface nahi mila")


def ports():
    rows, stats = [], {}
    for n in sorted(os.listdir("/sys/class/net")) if os.path.isdir("/sys/class/net") else []:
        if n.startswith(("en", "eth", "wl")):
            stats[n] = (pro.cmd(["ethtool", "-S", n])[1], carrier(n))
    rows.append(net_by_interface(stats, pro.cmd(["journalctl", "-k", "-b", "--no-pager"])[1]))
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
    return rows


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


def erase(dev, folder=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Reports")):
    if os.geteuid() != 0:
        print("Pehle sudo lagayein: sudo python3 Audit/extras.py --erase /dev/sdX")
        return 1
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
    os.makedirs(folder, exist_ok=True)
    start = time.strftime("%F %T")
    result = subprocess.call(pro.sudo(plan))
    cert = {"model": info.get("model"), "serial": info["serial"], "size": info.get("size"), "method": " ".join(plan),
            "start": start, "end": time.strftime("%F %T"), "exit_code": result,
            "note": "Sampled read-back only, not a full verification."}
    verified = result == 0 and batch2.readback(info["path"])
    cert.update(readback_sample_zero=verified, hpa_dco=batch2.parse_hpa(
        pro.cmd(pro.sudo(["hdparm", "-N", info["path"]]))[1], pro.cmd(pro.sudo(["hdparm", "--dco-identify", info["path"]]))[1]))
    batch2.certificate(cert, folder)
    return result
