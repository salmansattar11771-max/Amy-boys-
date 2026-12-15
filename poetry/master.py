#!/usr/bin/env python3
"""Poetry auto-mastering: raw vocal (+ optional song) -> studio-quality mix with smart pauses and mehfil reactions.

Inputs (push to the repo):
  poetry/input/vocal.*      raw mobile recording (m4a/wav/mp3)            [required]
  poetry/input/music.*      background song                              [optional]
  poetry/reference/*.mp4    clip that contains real audience 'wah wah'   [optional; reactions are cut from it]
  poetry/reactions/*.wav    ready-made reaction clips                    [optional]
  poetry/config.json        overrides, see DEFAULTS
"""
import glob, json, os, re, shutil, subprocess, sys, time
import numpy as np
import soundfile as sf

SR = 48000
OUT = os.getenv("OUT", "poetry/out")
SKIP_AI = os.getenv("SKIP_AI") == "1"
os.makedirs(OUT, exist_ok=True)
DEFAULTS = dict(
    pause_odd=1.5, pause_even=3.5, tail_pause=3.5, lead_in=0.6,
    min_gap=0.28, gap_db=-24.0, edge_pad_before=0.10, edge_pad_after=0.16, expected_lines=0,
    wah_db=-5.0, wah_lead=0.18, tail_hold=0.10, tail_decay=0.12, wah_delay=0.25, music_db=-11.0, music_fade_in=1.5, music_tail=0.0, music_end_boost_db=7.0, music_fade_out=2.5, music_xfade=1.5, music_voice_rel=-15.0, music_gap_rel=-6.0, music_end_rel=-3.0, music_intro=2.0, end_cheer_db=-3.0,
    duck_threshold=0.035, duck_ratio=8, duck_attack_ms=15, duck_release_ms=900,
    target_lufs=-14.0, whisper_model="medium",
)
CFG = dict(DEFAULTS)
if os.path.exists("poetry/config.json"):
    CFG.update(json.load(open("poetry/config.json")))
REPORT = {"config": CFG, "steps": []}


def log(msg):
    print(msg, flush=True); REPORT["steps"].append(msg)


def sh(cmd, check=True):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if check and r.returncode:
        print(" ".join(map(str, cmd))[:300]); print(r.stderr[-1200:]); raise SystemExit("failed: " + str(cmd[0]))
    return r


def first(pattern_list):
    for p in pattern_list:
        fs = sorted(glob.glob(p))
        if fs: return fs[0]
    return None


def to_wav(src, dst, sr=SR, ch=1):
    sh(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-vn", "-ac", str(ch), "-ar", str(sr), "-c:a", "pcm_f32le", dst])


def read(p):
    x, sr = sf.read(p, dtype="float32", always_2d=True); return x.mean(1) if x.shape[1] > 1 else x[:, 0], sr


def rms_db(x):
    return 20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-9)


def active_rms_db(x, sr=SR, thr_db=-45.0):
    hop = int(.02 * sr); n = len(x) // hop
    fr = x[:n * hop].reshape(n, hop); e = np.sqrt((fr ** 2).mean(1) + 1e-12); db = 20 * np.log10(e)
    act = db > np.percentile(db, 95) - 20
    return float(20 * np.log10(np.sqrt((fr[act] ** 2).mean()) + 1e-9)) if act.any() else rms_db(x)


# ------------------------------------------------------------------ 0. inputs
vocal_src = first(["poetry/input/vocal.*", "poetry/input/*vocal*", "poetry/input/*.m4a", "poetry/input/*.wav", "poetry/input/*.mp3"])
if not vocal_src: raise SystemExit("No vocal file found in poetry/input/ (name it vocal.m4a / vocal.wav ...)")
music_src = first(["poetry/input/music.*", "poetry/input/song.*", "poetry/input/*music*", "poetry/input/*song*", "poetry/input/*bg*"])
if music_src == vocal_src: music_src = None
log(f"vocal: {vocal_src}   music: {music_src}")
raw = f"{OUT}/raw48.wav"; to_wav(vocal_src, raw)

# ------------------------------------------------------------------ 1. denoise (DeepFilterNet -> RNNoise fallback)
def denoise(src, dst):
    if SKIP_AI:
        shutil.copy(src, dst); return "skipped"
    try:
        d = f"{OUT}/dfn"; os.makedirs(d, exist_ok=True)
        r = sh(["deepFilter", src, "-o", d], check=False)
        outs = sorted(glob.glob(os.path.join(d, "*.wav")), key=os.path.getmtime)
        if r.returncode == 0 and outs:
            shutil.copy(outs[-1], dst); return "DeepFilterNet"
        log("DeepFilterNet failed: " + ((r.stderr or "") + (r.stdout or ""))[-350:].replace("\n", " | "))
    except Exception as e:
        log("DeepFilterNet unavailable: " + repr(e)[:200])
    model = f"{OUT}/bd.rnnn"
    sh(["curl", "-sfL", "-o", model, "https://raw.githubusercontent.com/GregorR/rnnoise-models/master/beguiling-drafter-2018-08-30/bd.rnnn"], check=False)
    if os.path.exists(model) and os.path.getsize(model) > 1000:
        r = sh(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-af", f"arnndn=m={model}", "-c:a", "pcm_f32le", dst], check=False)
        if r.returncode == 0: return "RNNoise"
    sh(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-af", "highpass=f=90,afftdn=nr=18:nf=-45", "-c:a", "pcm_f32le", dst]); return "ffmpeg afftdn"


clean = f"{OUT}/clean48.wav"
engine = denoise(raw, clean); log(f"denoise engine: {engine}")
x, _ = read(clean)

# ------------------------------------------------------------------ 2. line detection (energy dips + Whisper word timestamps)
hop = int(.02 * SR); nfr = len(x) // hop
env_db = 20 * np.log10(np.sqrt((x[:nfr * hop].reshape(nfr, hop) ** 2).mean(1)) + 1e-9)
sm = np.convolve(env_db, np.ones(5) / 5, mode="same"); ref95 = np.percentile(sm, 95)
low = sm < ref95 + CFG["gap_db"]
runs, i = [], 0
while i < nfr:
    if low[i]:
        j = i
        while j < nfr and low[j]: j += 1
        runs.append((i * .02, j * .02)); i = j
    else: i += 1
speech_start = next((e for s, e in runs if s <= .05), 0.0)
speech_end = next((s for s, e in reversed(runs) if e >= nfr * .02 - .05), nfr * .02)
gaps = [(s, e) for s, e in runs if s > speech_start + .1 and e < speech_end - .1 and (e - s) >= CFG["min_gap"]]
if CFG["expected_lines"] and len(gaps) + 1 != CFG["expected_lines"]:
    keep = sorted(sorted(gaps, key=lambda g: g[1] - g[0], reverse=True)[:max(0, CFG["expected_lines"] - 1)])
    log(f"expected_lines={CFG['expected_lines']}: using {len(keep)} longest of {len(gaps)} gaps"); gaps = keep
bounds = [speech_start] + [v for g in gaps for v in g] + [speech_end]
lines = [(bounds[2 * k], bounds[2 * k + 1]) for k in range(len(gaps) + 1)]
lines = [(a, b) for a, b in lines if b - a > .25]
log(f"detected {len(lines)} lines: " + ", ".join(f"{a:.2f}-{b:.2f}" for a, b in lines))

words = []
if not SKIP_AI:
    try:
        from faster_whisper import WhisperModel
        w16 = f"{OUT}/clean16.wav"; to_wav(clean, w16, 16000)
        model = WhisperModel(CFG["whisper_model"], device="cpu", compute_type="int8")
        segs, info = model.transcribe(w16, language="ur", word_timestamps=True, vad_filter=False, beam_size=5)
        for s in segs:
            for w in (s.words or []): words.append((w.start, w.end, w.word.strip()))
        log(f"whisper ({CFG['whisper_model']}) words: {len(words)}")
        # whisper-assisted refinement: a long gap between consecutive words that energy missed becomes a boundary
        extra = []
        for (s1, e1, _), (s2, e2, _) in zip(words, words[1:]):
            if s2 - e1 >= 0.55 and not any(a - .1 <= (e1 + s2) / 2 <= b + .1 for a, b in gaps):
                extra.append((e1, s2))
        if extra and not CFG["expected_lines"]:
            log(f"whisper added {len(extra)} extra line boundaries: {[(round(a,2),round(b,2)) for a,b in extra]}")
            gaps = sorted(gaps + extra); bounds = [speech_start] + [v for g in gaps for v in g] + [speech_end]
            lines = [(bounds[2 * k], bounds[2 * k + 1]) for k in range(len(gaps) + 1)]
    except Exception as e:
        log(f"whisper skipped: {repr(e)[:160]}")
texts = []
for a, b in lines:
    t = " ".join(w for s, e, w in words if (s + e) / 2 >= a - .05 and (s + e) / 2 <= b + .05); texts.append(t)
REPORT["lines"] = [{"n": k + 1, "start": round(a, 2), "end": round(b, 2), "text": t} for k, ((a, b), t) in enumerate(zip(lines, texts))]

# ------------------------------------------------------------------ 3. smart pauses (odd line: short, even line: long)
fade = int(.008 * SR)
pieces, pause_info = [np.zeros(int(CFG["lead_in"] * SR), dtype=np.float32)], []
t_cursor = CFG["lead_in"]
for k, (a, b) in enumerate(lines):
    s0 = max(0, int((a - CFG["edge_pad_before"]) * SR)); s1 = min(len(x), int((b + CFG["edge_pad_after"]) * SR))
    ch = x[s0:s1].copy(); ch[:fade] *= np.linspace(0, 1, fade); ch[-fade:] *= np.linspace(1, 0, fade)
    pieces.append(ch); t_cursor += len(ch) / SR
    last = k == len(lines) - 1
    even = (k + 1) % 2 == 0
    pause = CFG["tail_pause"] if last else (CFG["pause_even"] if even else CFG["pause_odd"])
    pieces.append(np.zeros(int(pause * SR), dtype=np.float32))
    pause_info.append(dict(after_line=k + 1, start=round(t_cursor, 3), length=pause, long=bool(even or last)))
    t_cursor += pause
vocal_dry = np.concatenate(pieces); total_len = len(vocal_dry) / SR
sf.write(f"{OUT}/vocal_assembled_dry.wav", vocal_dry, SR, subtype="PCM_24")
log(f"assembled vocal {total_len:.1f}s with pauses: " + ", ".join(f"L{p['after_line']}:{p['length']}s" for p in pause_info))
REPORT["pauses"] = pause_info

# ------------------------------------------------------------------ 4. studio vocal chain
from pedalboard import Pedalboard, HighpassFilter, PeakFilter, HighShelfFilter, Compressor, Gain, Reverb, Delay, Limiter
stage1 = Pedalboard([HighpassFilter(90), PeakFilter(320, -1.8, 1.0), PeakFilter(150, 2.2, 0.7),
                     Compressor(threshold_db=-20, ratio=4.0, attack_ms=8, release_ms=140), Gain(4.0),
                     PeakFilter(4000, 3.0, 0.9), HighShelfFilter(10000, 1.5)])
v1 = stage1(vocal_dry[None, :].astype(np.float32), SR)[0]
sf.write(f"{OUT}/_v1.wav", v1, SR, subtype="PCM_24")
r = sh(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{OUT}/_v1.wav", "-af", "deesser=i=0.45:m=0.5:f=0.5", f"{OUT}/_v2.wav"], check=False)
if r.returncode:
    log("ffmpeg deesser unavailable, using dynamic EQ fallback")
    sh(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{OUT}/_v1.wav", "-af", "equalizer=f=7000:t=q:w=2:g=-2.5", f"{OUT}/_v2.wav"])
v2, _ = read(f"{OUT}/_v2.wav")
stage2 = Pedalboard([Reverb(room_size=0.45, damping=0.75, wet_level=0.13, dry_level=0.87, width=1.0),
                     Delay(delay_seconds=0.31, feedback=0.2, mix=0.09), Limiter(threshold_db=-1.0)])
vocal_fx = stage2(v2[None, :].astype(np.float32), SR)[0]
vocal_fx = vocal_fx[:len(vocal_dry)] if len(vocal_fx) >= len(vocal_dry) else np.pad(vocal_fx, (0, len(vocal_dry) - len(vocal_fx)))
gate = np.ones(len(vocal_fx), np.float32)      # every misra must END with its last word: delay echoes / trailing sounds die out quickly in the pause
for p_ in pause_info:
    g0 = int((p_["start"] + CFG["tail_hold"]) * SR); gn = min(len(gate) - g0, int((p_["length"] - CFG["tail_hold"]) * SR))
    if gn > 0: gate[g0:g0 + gn] = np.exp(-(np.arange(gn) / SR) / CFG["tail_decay"])
vocal_fx = (vocal_fx * gate).astype(np.float32)
sf.write(f"{OUT}/vocal_studio.wav", vocal_fx, SR, subtype="PCM_24")
v_level = active_rms_db(vocal_fx); log(f"vocal level (speech RMS): {v_level:.1f} dBFS")

# ------------------------------------------------------------------ 5. audience reactions ('wah wah') from the reference clip
WAH = re.compile(r"واہ|سبحان|ماشاء|ماشا|کیا بات|ارشاد|مکرر|زبردست|بہت خوب|^[ہھو]{4,}$")
def crowd_loud(a, target_db):
    """Make the crowd 'wah wah' loud and clear the same 50k-mic way: clean low end, presence, compression, then level to target + peak guard."""
    from pedalboard import Pedalboard as _PB, HighpassFilter as _HP, PeakFilter as _PF, Compressor as _C, Limiter as _L
    chain = _PB([_HP(130), _PF(250, -2.0, 0.8), _PF(3200, 3.5, 0.9), _PF(7500, 2.0, 0.8), _C(threshold_db=-26, ratio=3.5, attack_ms=4, release_ms=120)])
    y = chain(a.astype(np.float32).reshape(1, -1), SR).reshape(-1)
    for _ in range(4):    # level to target, then soft-clip peaks (-2.5 dBFS ceiling); repeat so the loudness really lands on target
        y = y * 10 ** ((target_db - active_rms_db(y)) / 20); y = 0.75 * np.tanh(y / 0.75)
    return y.astype(np.float32)


END_CHEER = None
def collect_reactions():
    global END_CHEER
    clips = []
    for f in sorted(glob.glob("poetry/reactions/*.wav") + glob.glob("poetry/reactions/*.mp3")):
        tmp = f"{OUT}/_r_{os.path.basename(f)}.wav"; to_wav(f, tmp); a, _ = read(tmp); clips.append((os.path.basename(f), a))
    ref = first(["poetry/reference/*.mp4", "poetry/reference/*.mov", "poetry/reference/*.m4a", "poetry/reference/*.mp3", "poetry/reference/*.wav"])
    if ref and not SKIP_AI:
        try:
            from faster_whisper import WhisperModel
            to_wav(ref, f"{OUT}/ref48.wav"); to_wav(ref, f"{OUT}/ref16.wav", 16000)
            ra, _ = read(f"{OUT}/ref48.wav")
            m = WhisperModel(CFG["whisper_model"], device="cpu", compute_type="int8")
            segs, _ = m.transcribe(f"{OUT}/ref16.wav", language="ur", word_timestamps=True, vad_filter=False, beam_size=5)
            ws = [(w.start, w.end, w.word.strip()) for s in segs for w in (s.words or [])]
            REPORT["reference_words"] = [(round(a, 2), round(b, 2), t) for a, b, t in ws]
            def reaction_like(t, d):
                return bool(WAH.search(t)) or not re.search(r"[\u0600-\u06FF]", t) or d > 2.0
            marks = [(a, b, t) for a, b, t in ws if reaction_like(t, b - a)]
            groups = []
            for a, b, t in marks:
                if groups and a - groups[-1][1] < 0.3: groups[-1] = (groups[-1][0], b, groups[-1][2] + " " + t)
                else: groups.append((a, b, t))
            log(f"reference: {len(ws)} words, {len(groups)} audience-reaction spans: {[(round(a,1), round(b,1), t[:12]) for a,b,t in groups][:10]}")
            if not groups:   # Whisper never wrote a literal 'wah': use stretches where the poet is silent but the crowd is audible
                spans = []; prev = 0.0
                for st_, e, tt in ws + [(len(ra) / SR, len(ra) / SR, "")]:
                    if st_ - prev >= 0.9: spans.append((prev + 0.10, st_ - 0.05, "gap"))
                    prev = max(prev, e)
                spans += [(a + 0.02, b - 0.02, t) for a, b, t in ws if b - a >= 0.85]   # long 'words' = crowd noise mis-heard as a word
                good = []
                for a, b, t in sorted(spans):
                    seg = ra[int(a * SR):int(b * SR)]
                    if len(seg) / SR >= 0.7 and 20 * np.log10(np.sqrt(np.mean(seg ** 2)) + 1e-9) > -34: good.append((a, b, t))
                groups = good; log(f"reference gap-based reaction spans: {[(round(a,1), round(b,1), t[:8]) for a,b,t in groups]}")
                for a, b, t in groups:
                    s1 = min(b, a + 4.6); clips.append((f"ref_{a:.1f}.wav", ra[int(a * SR):int(s1 * SR)]))
                groups = []
            for a, b, t in groups:
                s0, s1 = max(0, a - .04), min(len(ra) / SR, b + .12)
                if s1 - s0 > 4.6: s1 = s0 + 4.6
                if any((min(e, s1) - max(s0, st_) > .15) for st_, e, tt in ws if not reaction_like(tt, e - st_)): continue
                clips.append((f"ref_{s0:.1f}.wav", ra[int(s0 * SR):int(s1 * SR)]))
            try:   # the ending of the reference clip (where the people cheer when the poet finishes) -> reused after OUR voice ends
                last_end = max(e for _, e, _ in ws) if ws else 0.0
                tailc = ra[int((last_end + 0.03) * SR):]
                body = [a for n_, a in clips if n_.startswith("ref_") and 1.2 <= len(a) / SR <= 3.6]
                parts = [tailc] if len(tailc) > .15 * SR else []
                if body: parts.append(body[min(1, len(body) - 1)])
                if parts:
                    cx = int(.12 * SR); ch = parts[0].copy()
                    for nxt in parts[1:]:
                        if len(ch) > cx and len(nxt) > cx: f_ = np.linspace(1, 0, cx); ch = np.concatenate([ch[:-cx], ch[-cx:] * f_ + nxt[:cx] * (1 - f_), nxt[cx:]])
                        else: ch = np.concatenate([ch, nxt])
                    END_CHEER = ch[:int(4.2 * SR)]; log(f"end cheer built from reference ending: {len(END_CHEER)/SR:.1f}s (ending part {len(tailc)/SR:.2f}s)")
            except Exception as e2:
                log(f"end cheer skipped: {repr(e2)[:120]}")
        except Exception as e:
            log(f"reference extraction failed: {repr(e)[:200]}")
    uniq = {}
    for n, a in clips: uniq.setdefault(n, a)
    return [(n, a) for n, a in uniq.items() if .3 <= len(a) / SR <= 4.8]


reactions = collect_reactions()
log(f"reaction clips available: {len(reactions)} -> {[(n[:24], round(len(a)/SR,1)) for n, a in reactions][:8]}")
os.makedirs("poetry/reactions_extracted", exist_ok=True)
for n, a in reactions[:12]: sf.write(f"{OUT}/reaction_{n if n.endswith('.wav') else n + '.wav'}", a, SR)
def composite(clips, need=1.6, gap=.25):
    pool = sorted(clips, key=lambda c: -len(c[1])); out = []; short = [c for c in pool if len(c[1]) / SR < need]; long_ = [c for c in pool if len(c[1]) / SR >= need]
    while short:
        n, a = short.pop(0); name = n
        while len(a) / SR < need and short:
            n2, a2 = short.pop(); a = np.concatenate([a, np.zeros(int(gap * SR), dtype=np.float32), a2]); name += "+" + n2
        out.append((name, a))
    return sorted(long_ + out, key=lambda c: -len(c[1]))


wah = np.zeros(len(vocal_fx) + SR, dtype=np.float32); placed = []
reactions = composite(reactions) if reactions else reactions
if reactions:
    shorts = sorted(reactions, key=lambda c: len(c[1])); longs = list(reactions); ci_s = ci_l = 0
    for p in pause_info:      # EVERY misra gets the crowd, right at the end of its last word ("sath hi")
        lead = CFG["wah_lead"]; room = p["length"] + lead - 0.30
        if room < .4: continue
        if p["long"]: n, a = longs[ci_l % len(longs)]; ci_l += 1
        else: n, a = shorts[ci_s % len(shorts)]; ci_s += 1
        a = a.copy()[:int(room * SR)]
        fi, fo = min(len(a) // 3, int(.12 * SR)), min(len(a) // 2, int(.30 * SR))
        a[:fi] *= np.linspace(0, 1, fi); a[-fo:] *= np.linspace(1, 0, fo)
        target = v_level + CFG["wah_db"]; a = crowd_loud(a, target)
        st = max(0, int((p["start"] - lead) * SR)); wah[st:st + len(a)] += a[:len(wah) - st]
        placed.append(dict(after_line=p["after_line"], clip=n, at=round(p["start"] - lead, 2), length=round(len(a) / SR, 2), level_db=round(target, 1)))
else:
    log("WARNING: no reaction clips found; mixing without audience 'wah wah'")
REPORT["reactions_placed"] = placed
wah = wah[:len(vocal_fx)]; sf.write(f"{OUT}/reactions_track.wav", wah, SR, subtype="PCM_24")

# ------------------------------------------------------------------ 6. music + sidechain ducking, final mix, loudness
def demo_pad(dur):
    t = np.arange(int(dur * SR)) / SR; out = np.zeros(len(t))
    chords = [(220, 261.6, 329.6), (174.6, 220, 261.6), (196, 246.9, 293.7), (164.8, 207.7, 246.9)]
    for k in range(int(dur // 6) + 1):
        a, b = int(k * 6 * SR), min(len(t), int((k + 1) * 6 * SR))
        for f in chords[k % 4]:
            seg = np.sin(2 * np.pi * f * t[a:b]) + .4 * np.sin(2 * np.pi * 2 * f * t[a:b]); env = np.minimum(1, np.minimum((t[a:b] - t[a]) / 1.5, (t[b - 1] - t[a:b]) / 1.5 + .2)); out[a:b] += seg * env
    return (out / np.abs(out).max() * .5).astype(np.float32)


end_len = total_len + CFG["music_tail"]
mix_inputs = []
stereo = lambda m: np.stack([m, m], 1)
vs = np.pad(vocal_fx, (0, int(CFG["music_tail"] * SR)))
ws_ = np.pad(wah, (0, int(CFG["music_tail"] * SR)))
sf.write(f"{OUT}/_vocal_st.wav", stereo(vs), SR, subtype="PCM_24"); sf.write(f"{OUT}/_wah_st.wav", stereo(ws_), SR, subtype="PCM_24")
final_name = "final_master"
if music_src or os.getenv("DEMO_MUSIC") == "1":
    if music_src:
        to_wav(music_src, f"{OUT}/_music_raw.wav", SR, 2); m, _ = sf.read(f"{OUT}/_music_raw.wav", dtype="float32", always_2d=True)
    else:
        m = stereo(demo_pad(end_len)); final_name = "final_master_DEMO_music"; log("no music file: using a synthetic demo pad only to demonstrate ducking")
    # --- intro: music starts ~2 s before the first word; everything else shifts by PAD
    t0 = float(np.argmax(np.convolve(vocal_fx ** 2, np.ones(2205) / 2205, "same") > (1e-4) ** 2 * 100)) / SR
    PAD = max(0.0, CFG["music_intro"] - t0); pp = int(PAD * SR)
    vs = np.pad(vs, (pp, 0)); ws_ = np.pad(ws_, (pp, 0)); end_len = end_len + PAD
    tve = pause_info[-1]["start"] + PAD
    need = int(end_len * SR); xf = int(CFG["music_xfade"] * SR); base = m.copy(); loops = 1
    while len(m) < need + xf:      # background ended -> loop it again with a short crossfade (no hard cut)
        fo_ = np.linspace(1, 0, xf)[:, None]; m = np.concatenate([m[:-xf], m[-xf:] * fo_ + base[:xf] * (1 - fo_), base[xf:]]); loops += 1
    m = m[:need].copy(); vs = vs[:need]; ws_ = ws_[:need]
    if len(vs) < need: vs = np.pad(vs, (0, need - len(vs))); ws_ = np.pad(ws_, (0, need - len(ws_)))
    # voice-activity envelope: quick duck (25 ms), music swells back in ~350 ms after each misra
    win = int(.05 * SR); e_ = np.sqrt(np.convolve(vs ** 2, np.ones(win) / win, "same")); act = (e_ > 10 ** (-38 / 20)).astype(np.float32)
    aa = np.exp(-1 / (.025 * SR)); rr = np.exp(-1 / (.35 * SR)); env = np.zeros(need, np.float32); st_ = 0.0
    for i_ in range(need):
        st_ = aa * st_ + (1 - aa) * act[i_] if act[i_] > st_ else rr * st_ + (1 - rr) * act[i_]; env[i_] = st_
    rel = CFG["music_gap_rel"] * (1 - env) + CFG["music_voice_rel"] * env
    tt_ = np.arange(need) / SR; r_ = np.clip((tt_ - tve) / 1.2, 0, 1); rel = rel * (1 - r_) + CFG["music_end_rel"] * r_    # voice finished -> music up "full"
    gain = 10 ** ((v_level + rel - rms_db(m)) / 20)
    fi = int(1.0 * SR); gain[:fi] *= np.linspace(0, 1, fi); fo = int(CFG["music_fade_out"] * SR); gain[-fo:] *= np.linspace(1, 0, fo)
    mus = m * gain[:, None]
    # --- end cheer from the reference's own ending, right after our voice
    cheer_info = None
    if END_CHEER is not None:
        ch = crowd_loud(END_CHEER.copy(), v_level + CFG["end_cheer_db"])
        f1 = min(int(.02 * SR), len(ch) // 4); f2 = min(int(.9 * SR), len(ch) // 2); ch[:f1] *= np.linspace(0, 1, f1); ch[-f2:] *= np.linspace(1, 0, f2)
        ws_[int((tve - CFG["wah_lead"] - .02) * SR):] = 0; c0 = int((tve - CFG["wah_lead"]) * SR); seg_ = ch[:max(0, need - c0)]; ws_[c0:c0 + len(seg_)] += seg_
        cheer_info = dict(at=round(tve - CFG["wah_lead"], 2), seconds=round(len(seg_) / SR, 2), level_db=round(v_level + CFG["end_cheer_db"], 1))
    sf.write(f"{OUT}/_music_st.wav", mus, SR, subtype="PCM_24"); sf.write(f"{OUT}/music_ducked_stem.wav", mus, SR, subtype="PCM_24")
    sf.write(f"{OUT}/_vocal_st.wav", stereo(vs), SR, subtype="PCM_24"); sf.write(f"{OUT}/_wah_st.wav", stereo(ws_), SR, subtype="PCM_24")
    premix = np.stack([vs, vs], 1) + np.stack([ws_, ws_], 1) + mus; sf.write(f"{OUT}/_premix.wav", premix, SR, subtype="PCM_24")
    REPORT["music"] = dict(source_seconds=round(len(base) / SR, 2), loops=loops, intro_seconds=round(t0 + PAD, 2), pad_added=round(PAD, 2), voice_ends_at=round(tve, 2),
                           music_alone_after_voice=round(end_len - tve, 2), levels_rel_voice_db=dict(during_voice=CFG["music_voice_rel"], in_pauses=CFG["music_gap_rel"], after_voice=CFG["music_end_rel"]), end_cheer=cheer_info)
    for p_ in pause_info: p_["start"] += PAD
    for p_ in placed: p_["at"] = round(p_["at"] + PAD, 2)
    log(f"music: intro {t0 + PAD:.1f}s before first word, {CFG['music_voice_rel']} dB under voice, {CFG['music_gap_rel']} dB in pauses, {CFG['music_end_rel']} dB after voice; end cheer: {cheer_info}")
    cmd = None
else:
    fc = "[0:a][1:a]amix=inputs=2:normalize=0:duration=longest[mx]"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", f"{OUT}/_vocal_st.wav", "-i", f"{OUT}/_wah_st.wav"]
    log("no music file found: output = vocal + audience reactions (push poetry/input/music.* to enable ducking)")
if cmd is None:
    sh(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{OUT}/_premix.wav", "-af", f"loudnorm=I={CFG['target_lufs']}:TP=-1.5:LRA=9", "-ar", str(SR), "-c:a", "pcm_s24le", f"{OUT}/{final_name}.wav"])
else:
    fc += f";[mx]loudnorm=I={CFG['target_lufs']}:TP=-1.0:LRA=9[o]"
    sh(cmd + ["-filter_complex", fc, "-map", "[o]", "-ar", str(SR), "-c:a", "pcm_s24le", f"{OUT}/{final_name}.wav"])
sh(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{OUT}/{final_name}.wav", "-c:a", "libmp3lame", "-b:a", "320k", f"{OUT}/{final_name}.mp3"])

# ------------------------------------------------------------------ 7. report + timeline picture
try:
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    y, _ = read(f"{OUT}/{final_name}.wav"); fig, ax = plt.subplots(figsize=(12, 3.2)); tt = np.arange(len(y)) / SR
    ax.plot(tt[::50], y[::50], lw=.4, color="#1f77b4")
    for p in pause_info: ax.axvspan(p["start"], p["start"] + p["length"], color=("#f4b400" if p["long"] else "#bbbbbb"), alpha=.25)
    for p in placed: ax.axvline(p["at"], color="#d93025", lw=1.2)
    ax.set_title("final mix: grey = short pause, yellow = long pause, red = 'wah wah' start"); ax.set_xlabel("seconds"); fig.tight_layout(); fig.savefig(f"{OUT}/timeline.png", dpi=110)
except Exception as e:
    log(f"timeline skipped: {e}")
fin, _ = read(f"{OUT}/{final_name}.wav"); REPORT["final"] = dict(file=f"{final_name}.wav", seconds=round(len(fin) / SR, 2), peak_db=round(float(20 * np.log10(np.abs(fin).max() + 1e-9)), 2), denoise=engine)
json.dump(REPORT, open(f"{OUT}/report.json", "w"), ensure_ascii=False, indent=1, default=float)
for f in glob.glob(f"{OUT}/_*"): os.remove(f)
print("DONE", json.dumps(REPORT["final"], default=float), flush=True)
