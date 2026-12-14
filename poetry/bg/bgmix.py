"""Background-music mix + self-check ("listening") + auto-fix loop.
Inputs  : poetry/bg/in/{vocal_studio.wav, reactions_track.wav, report.json}  (from release poetry-10)
          poetry/bg/bed.mp3 (background, first 29 s)   poetry/bg/params.json
Outputs : poetry/bg/out/{final_with_bg.mp3,.wav, check_report.json, check.png}
"""
import json, os, re, sys, difflib, subprocess
import numpy as np, soundfile as sf
from scipy.signal import resample_poly, correlate
SR = 44100
D = os.path.dirname(os.path.abspath(__file__)); IN = f"{D}/in"; OUT = f"{D}/out"; os.makedirs(OUT, exist_ok=True)
P = json.load(open(f"{D}/params.json"))

def load(p, stereo=False):
    x, sr = sf.read(p, dtype="float32", always_2d=True)
    if sr != SR: x = np.stack([resample_poly(x[:, c], SR, sr) for c in range(x.shape[1])], 1).astype("float32")
    return x if stereo else x.mean(1)
def rdb(x): return 20 * np.log10(np.sqrt(np.mean(np.square(x))) + 1e-9)
def tp_db(x):
    y = resample_poly(x, 4, 1, axis=0); return 20 * np.log10(np.max(np.abs(y)) + 1e-9)
def lufs(x2):
    import pyloudnorm as pyln
    return pyln.Meter(SR).integrated_loudness(x2)

subprocess.run(f"ffmpeg -v error -y -i {D}/bed.mp3 -ac 2 -ar 44100 {OUT}/bed_raw.wav", shell=True, check=True)
bed_s = load(f"{OUT}/bed_raw.wav", True)
voc = load(f"{IN}/vocal_studio.wav"); wah = load(f"{IN}/reactions_track.wav")
rep = json.load(open(f"{IN}/report.json")); pauses = rep["pauses"]; N = len(voc)
def declip(x, thr=.999, pad=4):
    from scipy.interpolate import CubicSpline
    x = x.copy(); idx = np.where(np.abs(x) >= thr)[0]; n = 0
    if len(idx) == 0: return x, 0
    runs = np.split(idx, np.where(np.diff(idx) > 1)[0] + 1)
    for r in runs:
        a, b = r[0] - pad, r[-1] + pad
        if a < 0 or b >= len(x) or len(r) > 40: continue
        xs = np.r_[np.arange(a, r[0]), np.arange(r[-1] + 1, b + 1)]
        x[r] = CubicSpline(xs, x[xs])(r); n += len(r)
    return x, n
CLIP_BEFORE = int((np.abs(voc) >= .999).sum()); voc, _fixed = declip(voc)
pk = np.abs(voc).max(); lim = 10 ** (-2 / 20)
if pk > lim: voc = voc * (lim / pk)   # leave headroom: declipped peaks can overshoot

def best_splice(cur, cand_start, span=0.4, win=0.2):
    """slide the next patch start within +-span s so its first `win` s best matches the tail of `cur` (waveform correlation)"""
    w = int(win * SR); tail = cur[-w:].mean(1); best = (-2, cand_start)
    for off in np.arange(-span, span + 1e-9, 0.01):
        s = int((cand_start + off) * SR)
        if s < 0 or s + w >= len(bed_s): continue
        seg = bed_s[s:s + w].mean(1)
        c = float(np.dot(tail, seg) / (np.linalg.norm(tail) * np.linalg.norm(seg) + 1e-9))
        if c > best[0]: best = (c, cand_start + off)
    return best

def build_bed(xf_s, optimise):
    xf = int(xf_s * SR); out = bed_s[:int(P["bed_end"] * SR)].copy(); joins = []; k = 0
    while len(out) < N + xf:
        a, b = P["patches"][k % len(P["patches"])]; k += 1
        score = None
        if optimise: score, a2 = best_splice(out, a); b = b + (a2 - a); a = a2
        seg = bed_s[int(a * SR):int(b * SR)]
        fo = np.linspace(1, 0, xf)[:, None]
        joins.append(dict(at=round(len(out) / SR, 2), seg=[round(a, 2), round(b, 2)], corr=None if score is None else round(score, 3)))
        out = np.concatenate([out[:-xf], out[-xf:] * fo + seg[:xf] * (1 - fo), seg[xf:]])
    out = out[:N]; f = int(P["fade_in"] * SR); out[:f] *= np.linspace(0, 1, f)[:, None]
    g = int(P["fade_out"] * SR); out[-g:] *= np.linspace(1, 0, g)[:, None]
    return out, joins

def mix(optimise=True):
    out, joins = build_bed(P["xfade"], optimise)
    win = int(.05 * SR); e = np.sqrt(np.convolve(voc ** 2, np.ones(win) / win, "same")); act = (e > 10 ** (-38 / 20)).astype(float)
    a = np.exp(-1 / (.02 * SR)); r = np.exp(-1 / (P["release"] * SR)); env = np.zeros(N); s = 0.
    for i in range(N):
        s = a * s + (1 - a) * act[i] if act[i] > s else r * s + (1 - r) * act[i]; env[i] = s
    vdb = rdb(voc[act > 0]); bdb = rdb(out.mean(1))
    g_db = ((vdb + P["music_gap_rel"] - bdb) * (1 - env) + (vdb + P["music_talk_rel"] - bdb) * env)
    t = np.arange(N) / SR; last = pauses[-2]["start"] + pauses[-2]["length"]
    g_db = g_db + P["last_line_extra"] * np.clip((t - last) / .3, 0, 1)
    bedg = out * (10 ** (g_db / 20))[:, None]
    wa = np.abs(wah) > 1e-4; wah2 = wah * 10 ** ((vdb + P["wah_rel"] - rdb(wah[wa])) / 20)
    m = np.stack([voc, voc], 1) + bedg + np.stack([wah2, wah2], 1)
    # loudness to target, then true-peak guard
    m = m * 10 ** ((P["target_lufs"] - lufs(m)) / 20)
    tp = tp_db(m)
    if tp > P["tp_limit"]: m = m * 10 ** ((P["tp_limit"] - tp) / 20)
    return m, bedg, wah2, act, vdb, joins

_MDL = None
def whisper_text(path):
    global _MDL
    try:
        from faster_whisper import WhisperModel
    except Exception as ex:
        return None
    if _MDL is None: _MDL = WhisperModel("small", device="cpu", compute_type="int8")
    segs, _ = _MDL.transcribe(path, language="ur", vad_filter=False)
    return " ".join(s.text for s in segs)
norm = lambda s: re.sub(r"[^\w\s]", "", s or "").split()
def sim(a, b): return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()

base_text = None; base_lines = None
spans = [(b, e) for b, e in zip([0.0] + [p["start"] + p["length"] for p in pauses[:-1]], [p["start"] for p in pauses])]
def check(m, bedg, wah2, act, vdb, joins, it):
    global base_text
    sf.write(f"{OUT}/_tmp.wav", m, SR, subtype="PCM_24")
    ph = np.zeros(N, bool)
    for p in pauses: ph[int((p["start"] + .3) * SR):int((p["start"] + p["length"] - .3) * SR)] = True
    talk = (act > 0) & ~ph; mm = bedg.mean(1)
    res = dict(iteration=it, lufs=round(lufs(m), 2), true_peak_db=round(tp_db(m), 2),
               music_during_voice_db=round(rdb(mm[talk]), 1), music_in_pauses_db=round(rdb(mm[ph]), 1),
               wah_vs_voice_db=round(rdb(wah2[np.abs(wah2) > 1e-4]) - vdb, 1))
    res["music_rise_db"] = round(res["music_in_pauses_db"] - res["music_during_voice_db"], 1)
    # join check: energy jump (50 ms before vs after) in the bed alone + splice correlation
    jumps = []
    for j in joins:
        c = int(j["at"] * SR)
        if 0 < c < N - int(.1 * SR):
            jumps.append(abs(rdb(mm[c - int(.05 * SR):c]) - rdb(mm[c:c + int(.05 * SR)])))
    res["join_max_jump_db"] = round(max(jumps), 1) if jumps else 0.0
    res["joins"] = joins
    # click check: abrupt sample steps in final mix
    res["bed_click_max_step"] = round(float(np.abs(np.diff(mm)).max()), 3); res["voice_clipped_before_fix"] = CLIP_BEFORE; res["voice_clipped_after_fix"] = int((np.abs(voc) >= .999).sum())
    txt = whisper_text(f"{OUT}/_tmp.wav")
    if txt is not None:
        if base_text is None: base_text = whisper_text(f"{IN}/vocal_studio.wav") or ""
        res["whisper_text"] = txt; res["speech_clarity"] = round(sim(base_text, txt), 3)
        # per-line check: same time span of the dry voice vs the final mix
        global base_lines
        if base_lines is None:
            dry = load(f"{IN}/vocal_assembled_dry.wav"); base_lines = []
            for b, e in spans:
                sf.write(f"{OUT}/_l.wav", dry[int(b * SR):int(e * SR)], SR); base_lines.append(whisper_text(f"{OUT}/_l.wav") or "")
        per = []
        for k, (b, e) in enumerate(spans):
            sf.write(f"{OUT}/_l.wav", m.mean(1)[int(b * SR):int(e * SR)], SR); t2 = whisper_text(f"{OUT}/_l.wav") or ""
            per.append(dict(line=k + 1, dry=base_lines[k], mix=t2, same=round(sim(base_lines[k], t2), 2) if base_lines[k].strip() else None))
        res["per_line"] = per
    else: res["speech_clarity"] = None
    return res

def verdict(r):
    issues = []
    if abs(r["lufs"] - P["target_lufs"]) > 0.8: issues.append("lufs")
    if r["true_peak_db"] > -1.0: issues.append("peak")
    if r["music_rise_db"] < 6: issues.append("rise")
    if r["join_max_jump_db"] > 4: issues.append("join")
    if r["speech_clarity"] is not None and base_text and r["speech_clarity"] < 0.85: issues.append("clarity")
    if any(l["same"] is not None and l["same"] < 0.6 for l in r.get("per_line", [])): issues.append("clarity")
    if r.get("voice_clipped_after_fix", 0) > 0: issues.append("clip")
    return issues

history = []; best = None
for it in range(1, 6):
    m, bedg, wah2, act, vdb, joins = mix(optimise=True)
    r = check(m, bedg, wah2, act, vdb, joins, it); r["params"] = dict(P); r["issues"] = verdict(r); history.append(r)
    print(f"iter {it}:", {k: v for k, v in r.items() if k not in ("params", "joins", "whisper_text")}, flush=True)
    if best is None or len(r["issues"]) < len(best[1]["issues"]): best = (m, r)
    if not r["issues"]: break
    # ---- auto-fix
    if "rise" in r["issues"]: P["music_gap_rel"] += 2; P["release"] = max(.12, P["release"] - .05)
    if "join" in r["issues"]: P["xfade"] = min(.5, P["xfade"] + .15)
    if "clarity" in r["issues"]: P["music_talk_rel"] -= 3; P["last_line_extra"] -= 1
    if "lufs" in r["issues"] and "peak" in r["issues"]: P["tp_limit"] = -1.0
    if "clip" in r["issues"]: P["tp_limit"] = min(P["tp_limit"], -1.5)
    if "peak" in r["issues"]: P["tp_limit"] = min(P["tp_limit"], -1.5)
m, r = best
sf.write(f"{OUT}/final_with_bg.wav", m, SR, subtype="PCM_24")
subprocess.run(f"ffmpeg -v error -y -i {OUT}/final_with_bg.wav -b:a 192k {OUT}/final_with_bg.mp3", shell=True, check=True)
json.dump(dict(final=r, history=[{k: v for k, v in h.items() if k != "whisper_text"} for h in history]), open(f"{OUT}/check_report.json", "w"), ensure_ascii=False, indent=1, default=float)
json.dump(P, open(f"{D}/params.json", "w"), indent=1)   # tuned values get auto-pushed by the workflow
try:
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    t = np.arange(N) / SR; fig, ax = plt.subplots(2, 1, figsize=(11, 5), sharex=True)
    ax[0].plot(t, voc, lw=.3, c="#d33"); ax[0].set_title("voice"); ax[1].plot(t, bedg.mean(1), lw=.3, c="#36c"); ax[1].plot(t, wah2, lw=.3, c="#2a2")
    for p in pauses: ax[1].axvspan(p["start"], p["start"] + p["length"], alpha=.1)
    ax[1].set_title("music (blue) + wah (green)"); plt.tight_layout(); plt.savefig(f"{OUT}/check.png", dpi=110)
except Exception as ex: print("plot skipped", ex)
print("FINAL issues:", r["issues"], "DONE")
