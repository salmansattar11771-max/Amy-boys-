#!/usr/bin/env python3
"""Deep layer: VRAM test, desktop PSU rails, offline notes, and a read-only AI investigator.

The AI can only call the fixed functions below. They read report data already collected; none runs a
command, takes a path or changes anything. Python rules keep the score and verdict."""
import argparse, hashlib, json, os, re, shutil, signal, sqlite3, subprocess, sys, tarfile, tempfile, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import audit  # noqa: E402
import offline_db  # noqa: E402
import pro  # noqa: E402

VK_URL = ("https://github.com/GpuZelenograd/memtest_vulkan/releases/download/v0.5.0/"
          "memtest_vulkan-v0.5.0_DesktopLinux_X86_64.tar.xz")
VK_SHA = "0e058c28b9d0d6eb04f5edeebce73e8106f88c4ea307d46e98c715da61117d52"
VK_BIN = os.path.join(HERE, "tools", "memtest_vulkan")


def fetch_vulkan(dest=VK_BIN, url=VK_URL, sha=VK_SHA):
    """Download once onto the USB; refuse a file whose checksum differs."""
    if os.path.exists(dest):
        return True
    try:
        with urllib.request.urlopen(url, timeout=120) as resp:
            blob = resp.read()
    except OSError:
        return False
    if hashlib.sha256(blob).hexdigest() != sha:
        return False
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with tempfile.TemporaryFile() as fh:
        fh.write(blob)
        fh.seek(0)
        with tarfile.open(fileobj=fh) as tar, open(dest, "wb") as out:
            out.write(tar.extractfile("memtest_vulkan").read())
    os.chmod(dest, 0o755)
    return True


def vulkan_result(text):
    name = "GPU VRAM test"
    if "llvmpipe" in text.lower():
        return (name, "na", "sirf software renderer mila, asli VRAM test nahi hui")
    if "ERRORS FOUND" in text or "Error found" in text:
        return (name, "bad", "VRAM me errors mile")
    if "testing PASSed" in text:
        return (name, "ok", "errors nahi mile (test shuda hissa)")
    return (name, "na", "test poora nahi chala")


def vram_test(seconds=320):
    """The live USB session mounts the stick noexec sometimes, so run a copy from /tmp."""
    if not os.path.exists(VK_BIN):
        return ("GPU VRAM test", "na", "tool USB par nahi: python3 Audit/deep.py --fetch")
    with tempfile.TemporaryDirectory() as tmp:
        exe = shutil.copy(VK_BIN, os.path.join(tmp, "mv"))
        os.chmod(exe, 0o755)
        with open(os.path.join(tmp, "log"), "w+") as log:
            try:
                proc = subprocess.Popen([exe], cwd=tmp, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
                try:
                    proc.wait(seconds)
                except subprocess.TimeoutExpired:
                    proc.send_signal(signal.SIGINT)
                    try:
                        proc.wait(30)
                    except subprocess.TimeoutExpired:
                        proc.kill()
            except OSError:
                return ("GPU VRAM test", "na", "tool chal nahi saka")
            log.seek(0)
            return vulkan_result(log.read())


RAILS = {"12": 12.0, "5": 5.0, "3.3": 3.3}


def psu_rows(sensors_text, mode):
    """Desktop only. Board sensor labels are often wrong, so a bad value is only a suspicion."""
    if mode != "desktop":
        return []
    found = []
    for label, value in re.findall(r"^\s*\+?(12|5|3\.3)\s?V[^:\n]*:\s*\+?([\d.]+)\s*V", sensors_text or "", re.M | re.I):
        nominal, v = RAILS[label], float(value)
        if v > 0.5:
            found.append((abs(v - nominal) / nominal > 0.05, "+%sV=%.2f" % (label, v)))
    if not found:
        return [("PSU voltage", "na", "board sensor voltage nahi batata; multimeter/PSU tester se check karein")]
    return [("PSU voltage", "warn" if any(b for b, _ in found) else "ok",
             ", ".join(t for _, t in found) + (" (shak: 5% se bahar, meter se tasdeeq karein)" if any(b for b, _ in found) else ""))]


NOTES = [
    ("WHEA hardware error", "Windows logs processor, memory and PCIe hardware errors as Microsoft-Windows-WHEA-Logger. Repeated entries need a hardware check."),
    ("Kernel-Power 41", "Windows was restarted without a clean shutdown: power cut, held power button, crash or power fault. One or two are not proof of a fault."),
    ("SSD percentage used", "Vendor estimate of rated write endurance consumed. 100 does not mean the drive has failed."),
    ("HSI firmware security", "HSI:0 means firmware security settings are weak or disabled, for example Secure Boot off. It is not a broken part."),
    ("rfkill blocked wifi bluetooth", "Airplane mode or a hardware switch blocks radios. Turn it off and test again before calling it a fault."),
    ("Ethernet 100 Mb/s link drop", "Often caused by a cable, router port or replugging. Retest with another cable."),
]


def db_notes(query):
    """Retrieval over the offline database: PCI names that match the question."""
    words = [w for w in re.findall(r"[A-Za-z0-9]{3,}", str(query))][:3]
    return [("PCI " + i, n) for w in words for i, n in offline_db.query(
        "SELECT id, name FROM pci WHERE name LIKE ? LIMIT 3", ("%" + w + "%",))]


def dmesg_errors(text):
    pattern = r"mce:|hardware error|AER:|I/O error|nvme.*(timeout|reset)|EDAC|critical temperature"
    return [line[-200:] for line in text.splitlines() if re.search(pattern, line, re.I)][-20:]


def pick(ram=None, available=None):
    """16 GB class machines get the bigger Qwen3 model if it is on the USB."""
    ram = audit.ram_gb() if ram is None else ram
    if ram >= 15:
        if available is None:
            try:
                available = [m["name"] for m in audit._ollama("/api/tags", timeout=10).get("models", [])]
            except Exception:
                available = []
        if "qwen3:8b" in available:
            return "qwen3:8b"
    return audit.pick_model() if ram >= 5 else None


def search_notes(query):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE VIRTUAL TABLE n USING fts5(title, body)")
    db.executemany("INSERT INTO n VALUES (?, ?)", NOTES + db_notes(query))
    words = re.findall(r"[A-Za-z0-9]+", str(query))[:8]
    if not words:
        return []
    q = " OR ".join('"%s"' % w for w in words)
    return ["%s: %s" % r for r in db.execute("SELECT title, body FROM n WHERE n MATCH ? ORDER BY rank LIMIT 3", (q,))]


def evidence(report):
    """Only the problem rows, so a small model is not flooded."""
    bad = [{"part": f.get("name"), "status": f.get("status"), "detail": str(f.get("detail"))[:200]}
           for f in report.get("findings", []) if str(f.get("status", "")).lower() in ("warn", "bad")]
    extra = [{"part": n, "status": s, "detail": str(d)[:200]}
             for n, s, d in (report.get("extras") or {}).get("rows", []) if s in ("warn", "bad")]
    return (bad + extra)[:15]


def tools_for(report):
    x = report.get("extras") or {}
    hw = x.get("hardware") or {}
    cpu = next((str(f.get("detail")) for f in report.get("findings", []) if f.get("key") == "cpu"), "")
    return {
        "get_problems": lambda **_: evidence(report),
        "get_hardware": lambda **_: x.get("hardware") or {},
        "get_windows_history": lambda **_: x.get("windows_history") or {},
        "get_smart_errors": lambda **_: hw.get("storage") or {},
        "get_dmesg_hw_errors": lambda **_: dmesg_errors(pro.cmd(["journalctl", "-k", "-b", "--no-pager"])[1]),
        "lookup_pci_id": lambda query="", **_: offline_db.lookup_pci(query) or "maloom nahi",
        "lookup_cpu_specs": lambda query="", **_: offline_db.lookup_cpu(query or cpu) or "maloom nahi",
        "lookup_smart_reliability": lambda query="", **_:
            offline_db.lookup_smart(query or (hw.get("storage") or {}).get("model") or "") or "maloom nahi",
        "get_thermal_summary": lambda **_: [f.get("detail") for f in report.get("findings", []) if f.get("key") in ("temps", "stress", "heat")],
        "search_notes": lambda query="", **_: search_notes(query),
    }


def schema(tools):
    return [{"type": "function", "function": {"name": n, "description": n.replace("_", " "), "parameters": {
        "type": "object", "properties": {"query": {"type": "string"}} if n == "search_notes" or n.startswith("lookup_") else {}}}}
        for n in tools]


def text_call(content):
    """Small models sometimes print the tool call as JSON text instead of using tool_calls."""
    m = re.search(r"\{.*\}", content or "", re.S)
    try:
        d = json.loads(m.group(0)) if m else None
    except ValueError:
        return None
    if isinstance(d, dict) and isinstance(d.get("name"), str):
        return [{"function": {"name": d["name"], "arguments": d.get("arguments") or {}}}]
    return None


def ask(report, question, model, chat=None, turns=5):
    """Multi-turn tool loop. Returns text or None."""
    chat = chat or (lambda payload: audit._ollama("/api/chat", payload, timeout=600))
    tools = tools_for(report)
    messages = [{"role": "system", "content": "Tum read-only hardware investigator ho. Sirf tools ke data se Roman Urdu "
                 "me chhota jawab do. Data na ho to 'maloom nahi' kaho. Score aur faisla mat badlo."},
                {"role": "user", "content": question},
                # evidence up front, so a model that ignores tools still has the facts
                {"role": "system", "content": "Masle: " + json.dumps(evidence(report), ensure_ascii=False)}]
    try:
        for _ in range(turns):
            msg = chat({"model": model, "messages": messages, "tools": schema(tools), "stream": False,
                        "options": {"num_ctx": 8192}}).get("message", {})
            calls = msg.get("tool_calls")
            if not calls:
                calls = text_call(msg.get("content"))
                if calls and calls[0]["function"]["name"] not in tools:
                    calls = None
            if not calls:
                text = re.sub(r"<think>.*?</think>", "", msg.get("content") or "", flags=re.S).strip()
                return None if not text or text.startswith(("{", "<tool_call")) else text[:2000]
            messages.append(dict(msg, role="assistant"))
            for call in calls:
                fn = call.get("function", {})
                name, args = fn.get("name"), fn.get("arguments") or {}
                result = tools[name](**args) if name in tools and isinstance(args, dict) else "unknown tool"
                messages.append({"role": "tool", "tool_name": name, "content": json.dumps(result, ensure_ascii=False)[:4000]})
    except Exception:            # AI is optional: any failure leaves the rule report intact
        return None
    return None


def investigate(report, model=None, chat=None):
    model = model or pick()
    if not model:
        return None
    return ask(report, "Masle aapas me jor kar dekho: kaunsa asli kharabi ho sakta hai, kaunsa setting/cable, "
                       "aur khareedar aage kya check kare?", model, chat)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Deep checks")
    ap.add_argument("folder", nargs="?")
    ap.add_argument("--fetch", action="store_true", help="download VRAM test tool to the USB (0.3 MB)")
    ap.add_argument("--ask", action="store_true", help="ask questions about one report")
    a = ap.parse_args(argv)
    if a.fetch:
        ok = fetch_vulkan()
        print("VRAM tool tayyar" if ok else "Download nahi hua")
        return 0 if ok else 1
    if not (a.folder and a.ask):
        ap.error("report folder aur --ask dein")
    with open(os.path.join(a.folder, "report.json"), encoding="utf-8") as fh:
        report = json.load(fh)
    model = pick()
    if not model:
        print("AI model nahi mila: bash setup.sh --lite")
        return 1
    while True:
        try:
            q = input("\nSawal (khali Enter = bahar): ").strip()
        except (EOFError, KeyboardInterrupt):
            return 0
        if not q:
            return 0
        print(ask(report, q, model) or "AI jawab nahi de saka")


if __name__ == "__main__":
    sys.exit(main())
