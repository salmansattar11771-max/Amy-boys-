#!/usr/bin/env python3
"""Deep layer: VRAM test, desktop PSU rails, offline notes, and a read-only AI investigator.

The AI can only call the fixed functions below. They read report data already collected; none runs a
command, takes a path or changes anything. Python rules keep the score and verdict."""
import argparse, hashlib, json, os, re, shutil, signal, subprocess, sys, tarfile, tempfile, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import audit  # noqa: E402
import offline_db  # noqa: E402
import parsers  # noqa: E402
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


def dmesg_errors(text):
    pattern = r"mce:|hardware error|AER:|I/O error|nvme.*(timeout|reset)|EDAC|critical temperature"
    return [line[-200:] for line in text.splitlines() if re.search(pattern, line, re.I)][-20:]


def context(ram):
    return 4096 if ram < 12 else 8192


def pick(ram=None, available=None):
    """Under 5.5 GB: no AI. Up to 15 GB: qwen3:4b. 16 GB class: qwen3:8b."""
    ram = audit.ram_gb() if ram is None else ram
    if ram < 5.5:
        return None
    if available is None:
        try:
            available = [m["name"] for m in audit._ollama("/api/tags", timeout=10).get("models", [])]
        except Exception:
            return None
    order = (["qwen3:8b"] if ram >= 15 else []) + ["qwen3:4b", "qwen2.5:3b"]
    return next((m for m in order if m in available), None)


def search_notes(query):
    """Unified index on the USB; the built-in notes when the database is missing."""
    hits = offline_db.search(query)
    if hits:
        return hits
    words = [w.lower() for w in re.findall(r"[A-Za-z0-9]{3,}", str(query))]
    return ["%s: %s" % n for n in offline_db.NOTES if any(w in (n[0] + n[1]).lower() for w in words)][:3]


def disk_device():
    for name in ("/dev/nvme0n1", "/dev/sda"):
        if os.path.exists(name):
            return name
    return None


def smart_live(kind, run=None, device=None):
    """smartctl without sudo. If the system refuses, say so instead of guessing."""
    run = run or pro.cmd
    device = device or disk_device()
    if not device:
        return "drive nahi mili"
    code, text = run(["smartctl", "-l", kind, device])
    parsed = parsers.smartctl_errors(text) if kind == "error" else parsers.smartctl_selftest(text)
    return "live read ki ijazat ya data nahi" if parsed is None else {kind: parsed}


def nvme_errors_live(run=None):
    code, text = (run or pro.cmd)(["nvme", "error-log", "/dev/nvme0", "-o", "json"])
    n = parsers.error_log(text) if code == 0 else None
    return "live read ki ijazat ya NVMe nahi" if n is None else {"error_entries": n}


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
        "get_smart_error_log": lambda **_: smart_live("error"),
        "get_smart_selftest_log": lambda **_: smart_live("selftest"),
        "get_nvme_error_log": lambda **_: nvme_errors_live(),
        "lookup_edid": lambda query="", **_: (offline_db.lookup_edid(query[:3], int(query[3:], 16))
                                              if re.fullmatch(r"[A-Za-z]{3}[0-9A-Fa-f]{4}", query) else None) or "maloom nahi",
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
                        "options": {"num_ctx": context(audit.ram_gb())}}).get("message", {})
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
