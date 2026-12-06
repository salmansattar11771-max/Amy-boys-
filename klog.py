import json, glob, re
for f in glob.glob("kout/*.log"):
    txt = open(f, encoding="utf-8", errors="ignore").read()
    try:
        ev = json.loads(txt); data = "".join(e.get("data", "") for e in ev)
    except Exception:
        data = txt
    skip = ("it/s]", "s/it]", "Loading", "Downloading", "Fetching")
    lines = [l for l in re.split(r"[\r\n]+", data) if l.strip() and not any(k in l for k in skip)]
    keys = ("Traceback", "Error", "error", "NO INTERNET", "INTERNET OK", "GPU:", "image ", "clip ", "FILES", "OutOfMemory", "CUDA")
    idx = [i for i, l in enumerate(lines) if any(k in l for k in keys)]
    keep = sorted(set(j for i in idx for j in range(max(0, i - 1), min(len(lines), i + 10))))
    print(f"total log lines: {len(lines)}")
    for j in keep[:160]: print(lines[j][:250])
