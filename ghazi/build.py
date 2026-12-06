#!/usr/bin/env python3
"""Commander Ghazi Ep1: audio-first Ken Burns pipeline (CPU only; images via free FLUX API)."""
import asyncio, math, os, random, subprocess, sys, time, urllib.parse, wave
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor
import numpy as np
sys.path.insert(0, os.path.dirname(__file__))
import story as S
import tashkeel as TK

OUT = os.getenv("OUT", "out"); IMG = f"{OUT}/img"; CLP = f"{OUT}/clips"; AUD = f"{OUT}/aud"; SEGD = f"{OUT}/seg"
for d in (OUT, IMG, CLP, AUD, SEGD): os.makedirs(d, exist_ok=True)
FAKE = os.getenv("FAKE") == "1"
NSEG = int(os.getenv("GH_SEGS", "15"))
W, H, FPS, SR, XF = int(os.getenv("VW", 1920)), int(os.getenv("VH", 1080)), 30, 44100, 0.35
SEGS = S.SEGS[:NSEG]


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        print(" ".join(cmd)[:300]); print(r.stderr[-1500:]); raise SystemExit("failed: " + cmd[0])
    return r.stdout


def dur(p): return float(sh(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", p]).strip())


def load_wav(p):
    sh(["ffmpeg", "-y", "-loglevel", "error", "-i", p, "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le", p + ".wav"])
    with wave.open(p + ".wav") as w: return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768


def save_wav(p, x):
    with wave.open(p, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


# ------------------------------------------------------------------ 1. voices
def clean(t):
    t = " ".join(t.replace('"', "").split())
    return TK.apply(t) if os.getenv("TASHKEEL", "1") == "1" else t


async def tts_all():
    import edge_tts
    sem = asyncio.Semaphore(3)
    async def one(seg):
        sid, voice, pitch, rate = seg[0], seg[1], seg[2], seg[3]
        p = f"{AUD}/seg_{sid:02d}.mp3"
        async with sem:
            for k in range(5):
                try:
                    await edge_tts.Communicate(clean(seg[8]), voice, rate=rate, pitch=pitch).save(p)
                    if os.path.getsize(p) > 3000: return
                except Exception as e:
                    print("tts retry", sid, e); await asyncio.sleep(3 + k)
        raise SystemExit(f"tts failed seg {sid}")
    await asyncio.gather(*[one(s) for s in SEGS])


def make_voices():
    if os.getenv("VOICE_DIR"):
        import shutil
        for s in SEGS: shutil.copy(f"{os.environ['VOICE_DIR']}/voice_seg{s[0]:02d}.mp3", f"{AUD}/seg_{s[0]:02d}.mp3")
        return {s[0]: load_wav(f"{AUD}/seg_{s[0]:02d}.mp3") for s in SEGS}
    if FAKE:
        for s in SEGS:
            n = int(SR * (3 + len(s[8]) / 40)); t = np.arange(n) / SR
            save_wav(f"{AUD}/seg_{s[0]:02d}.wav_fake", (np.sin(2 * math.pi * 140 * t) * (np.sin(t * 7) ** 2) * .5).astype(np.float32))
            sh(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{AUD}/seg_{s[0]:02d}.wav_fake", "-f", "mp3", f"{AUD}/seg_{s[0]:02d}.mp3"])
    else:
        asyncio.run(tts_all())
    return {s[0]: load_wav(f"{AUD}/seg_{s[0]:02d}.mp3") for s in SEGS}


VOICE = make_voices()
T_SEG = {s[0]: len(VOICE[s[0]]) / SR + 0.5 for s in SEGS}
TOTAL = sum(T_SEG.values())
print(f"voices ready: {len(SEGS)} segments, total {TOTAL:.1f}s = {TOTAL/60:.1f} min", flush=True)

# ------------------------------------------------------------------ 2. images
def prompt_for(seg, k, idx):
    sid, chars, scene = seg[0], seg[6], seg[7]
    cd = " ".join(S.CHARS[c] + "." for c in chars)
    return f"{S.STYLE}. {scene}. {cd} {S.SHOTS[idx % len(S.SHOTS)]}."


def fetch_image(job):
    clip, prompt, path = job
    if os.path.exists(path): return clip, True
    if os.getenv('NO_POLL') == '1': return clip, False
    if FAKE:
        from PIL import Image, ImageDraw
        im = Image.new("RGB", (1344, 768), (40 + clip * 2 % 200, 60, 90)); ImageDraw.Draw(im).text((50, 50), str(clip), fill=(255, 255, 255)); im.save(path); return clip, True
    import requests
    from PIL import Image
    import io
    q = urllib.parse.quote(prompt[:1400])
    url = f"https://image.pollinations.ai/prompt/{q}?width=1344&height=768&seed={1000 + clip}&nologo=true&model=flux"
    for i in range(6):
        try:
            r = requests.get(url, timeout=180)
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("image") and len(r.content) > 8000:
                im = Image.open(io.BytesIO(r.content)).convert("RGB"); w, h = im.size
                im.crop((0, 0, w, int(h * 0.93))).save(path, quality=95); return clip, True
            print("img status", clip, r.status_code, flush=True)
        except Exception as e:
            print("img retry", clip, repr(e)[:120], flush=True)
        time.sleep(6 + i * 8)
    return clip, False


jobs, clip_seg = [], {}
c = 0
for seg in SEGS:
    for k in range(seg[4]):
        c += 1; clip_seg[c] = seg[0]
        jobs.append((c, prompt_for(seg, k, k), f"{IMG}/{c:03d}.jpg"))
t0 = time.time()
with ThreadPoolExecutor(int(os.getenv("IMG_THREADS", "3"))) as ex:
    done = 0
    for clip, ok in ex.map(fetch_image, jobs):
        done += 1
        if done % 10 == 0: print(f"images {done}/{len(jobs)} ({time.time()-t0:.0f}s)", flush=True)
missing = [j[0] for j in jobs if not os.path.exists(j[2])]
for m in missing:  # fallback: copy nearest earlier/later image
    for off in range(1, 110):
        for cand in (m - off, m + off):
            p = f"{IMG}/{cand:03d}.jpg"
            if cand >= 1 and os.path.exists(p) and cand not in missing:
                open(f"{IMG}/{m:03d}.jpg", "wb").write(open(p, "rb").read()); break
        else: continue
        break
print(f"images done in {time.time()-t0:.0f}s; fallback used for {len(missing)} clips: {missing}", flush=True)

# ------------------------------------------------------------------ 3. Ken Burns clips (parallel)
def zoom_expr(motion, N):
    cx, cy = "x='iw/2-(iw/zoom/2)'", "y='ih/2-(ih/zoom/2)'"
    if motion == "zin":  return f"z='1+0.18*on/{N}':{cx}:{cy}"
    if motion == "zout": return f"z='1.16-0.16*on/{N}':{cx}:{cy}"
    if motion == "susp": return f"z='1+0.22*on/{N}':{cx}:{cy}"
    if motion == "panr": return f"z='1.12':x='(iw-iw/zoom)*on/{N}':{cy}"
    if motion == "panl": return f"z='1.12':x='(iw-iw/zoom)*(1-on/{N})':{cy}"
    return (f"z='1.04+0.12*min(on,14)/14+0.04*on/{N}':"
            f"x='iw/2-(iw/zoom/2)+sin(on*1.7)*9*max(0,1-on/20)':y='ih/2-(ih/zoom/2)+cos(on*2.1)*6*max(0,1-on/20)'")


def render_clip(a):
    clip, motion, L = a
    N = max(2, int(round(L * FPS)))
    vf = f"scale={int(W*1.5)}:{int(H*1.5)}:force_original_aspect_ratio=increase:flags=lanczos,crop={int(W*1.5)}:{int(H*1.5)},zoompan={zoom_expr(motion, N)}:d={N}:s={W}x{H}:fps={FPS},format=yuv420p"
    sh(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{IMG}/{clip:03d}.jpg", "-vf", vf, "-frames:v", str(N),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", f"{CLP}/{clip:03d}.mp4"])
    return clip


plan, c = [], 0
seg_clips = {}
for seg in SEGS:
    n = seg[4]; L = (T_SEG[seg[0]] + (n - 1) * XF) / n
    ids = []
    for k in range(n):
        c += 1; plan.append((c, seg[5], L)); ids.append(c)
    seg_clips[seg[0]] = (ids, L)
t0 = time.time()
with ProcessPoolExecutor(os.cpu_count() or 2) as ex:
    for i, _ in enumerate(ex.map(render_clip, plan)):
        if (i + 1) % 15 == 0: print(f"clips {i+1}/{len(plan)} ({time.time()-t0:.0f}s)", flush=True)
print(f"clips rendered in {time.time()-t0:.0f}s", flush=True)

# ------------------------------------------------------------------ 4. per-segment xfade + concat
seg_files = []
for seg in SEGS:
    ids, L = seg_clips[seg[0]]; out = f"{SEGD}/seg_{seg[0]:02d}.mp4"
    if len(ids) == 1:
        sh(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{CLP}/{ids[0]:03d}.mp4", "-c", "copy", out])
    else:
        inp = []; [inp.extend(["-i", f"{CLP}/{i:03d}.mp4"]) for i in ids]
        fc, cur, prev = [], L, "[0:v]"
        for k in range(1, len(ids)):
            off = cur - XF; lab = f"[v{k}]"
            fc.append(f"{prev}[{k}:v]xfade=transition=fade:duration={XF}:offset={off:.3f}{lab}"); prev = lab; cur = cur + L - XF
        sh(["ffmpeg", "-y", "-loglevel", "error"] + inp + ["-filter_complex", ";".join(fc), "-map", prev, "-c:v", "libx264",
            "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS), out])
    seg_files.append(out)
open(f"{OUT}/seglist.txt", "w").write("".join(f"file '{os.path.abspath(f)}'\n" for f in seg_files))
sh(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", f"{OUT}/seglist.txt", "-c", "copy", f"{OUT}/video_only.mp4"])
VDUR = dur(f"{OUT}/video_only.mp4")
print(f"video {VDUR:.2f}s vs audio plan {TOTAL:.2f}s", flush=True)

# ------------------------------------------------------------------ 5. audio: voice timeline, SFX, BGM, ducking
n_total = int(TOTAL * SR) + SR
voice = np.zeros(n_total, dtype=np.float32); seg_start = {}; t = 0.0
for seg in SEGS:
    seg_start[seg[0]] = t; v = VOICE[seg[0]]; a = int(t * SR); voice[a:a + len(v)] += v; t += T_SEG[seg[0]]


def add(buf, at, w, gain=1.0):
    a = int(at * SR)
    if a < 0 or a >= len(buf): return
    n = min(len(w), len(buf) - a); buf[a:a + n] += w[:n] * gain


rng = np.random.RandomState(5)
def noise(d): return rng.randn(int(d * SR)).astype(np.float32)
def env(n, dec): return np.exp(-np.arange(n) / (SR * dec)).astype(np.float32)
def lp(x, a):
    y = np.zeros_like(x); s = 0.0
    for i in range(len(x)): s += a * (x[i] - s); y[i] = s
    return y
def fx_thud(f=70, d=.3, g=1.0): k = int(d * SR); tt = np.arange(k) / SR; return (np.sin(2 * np.pi * f * tt * (1 - 1.5 * tt)) * np.exp(-tt * 18) * g).astype(np.float32)
def fx_clang(): k = int(1.4 * SR); tt = np.arange(k) / SR; return sum(np.sin(2 * np.pi * f * tt) * a for f, a in ((420, .5), (905, .35), (1380, .25), (2210, .15))).astype(np.float32) * np.exp(-tt * 5) * .6
def fx_glass():
    k = int(1.2 * SR); x = noise(1.2) * env(k, .06) * .7; tt = np.arange(k) / SR
    for _ in range(14): f = rng.uniform(2500, 7500); o = rng.uniform(0, .9); x[int(o * SR):] += (np.sin(2 * np.pi * f * tt[:k - int(o * SR)]) * np.exp(-tt[:k - int(o * SR)] * 18) * .15)
    return x
def fx_sizzle(d=2.0): k = int(d * SR); x = noise(d) - lp(noise(d), .3); return (x * np.sin(np.pi * np.arange(k) / k) * .25).astype(np.float32)
def fx_fire(d):
    k = int(d * SR); base = lp(noise(d), .02) * .5; out = base.copy()
    for _ in range(int(d * 14)):
        a = rng.randint(0, max(1, k - 900)); out[a:a + 900] += rng.randn(900).astype(np.float32) * env(900, .004) * rng.uniform(.2, .6)
    return out * .35
def fx_punch():
    a = fx_thud(110, .25, .9); b = (noise(.25) * env(int(.25 * SR), .03) * .35); n = min(len(a), len(b)); return a[:n] + b[:n]
def fx_door():
    a = fx_thud(90, .25, .8); b = np.pad(fx_thud(900, .05, .3), (int(.04 * SR), 0)); n = max(len(a), len(b)); o = np.zeros(n, dtype=np.float32); o[:len(a)] += a; o[:len(b)] += b; return o
def fx_phone(d=2.6):
    k = int(d * SR); tt = np.arange(k) / SR; g = ((tt % 1.3) < .5).astype(np.float32); return ((np.sin(2 * np.pi * 880 * tt) + np.sin(2 * np.pi * 1180 * tt)) * g * .22).astype(np.float32)
def fx_drone(d): k = int(d * SR); tt = np.arange(k) / SR; return ((np.sin(2 * np.pi * 55 * tt) + .6 * np.sin(2 * np.pi * 82.4 * tt)) * .25 * np.minimum(1, tt / 2)).astype(np.float32)
def fx_step(): return fx_thud(80, .15, .45)
def fx_book(): return fx_thud(140, .2, .6)

SFXDIR = os.getenv("SFXDIR", "")
SAMPLES = {}
def _tile(a, d):
    n = int(d * SR)
    if len(a) >= n: return a[:n].copy()
    xf = min(int(.4 * SR), len(a) // 3); out = a.copy()
    while len(out) < n:
        out[-xf:] = out[-xf:] * np.linspace(1, 0, xf) + a[:xf] * np.linspace(0, 1, xf)
        out = np.concatenate([out, a[xf:]])
    return out[:n]
if SFXDIR and os.path.isdir(SFXDIR):
    for nm, mx_d in (("fire", 99), ("sizzle", 3.5), ("thud", 2.5), ("door", 2.5), ("step", 1.5), ("glass", 3.5), ("book", 2.5), ("clang", 3.5), ("punch", 2.0), ("phone", 6.0), ("drone", 99)):
        f = f"{SFXDIR}/{nm}.wav"
        if os.path.exists(f):
            a = load_wav(f); a = a[:int(mx_d * SR)] if mx_d < 99 else a
            k = np.where(np.abs(a) > .02 * max(1e-6, np.abs(a).max()))[0]
            if len(k): a = a[max(0, k[0] - 200):k[-1] + 200]
            a = a / (np.abs(a).max() + 1e-9) * .85; fd = min(len(a) // 4, int(.03 * SR)); a[:fd] *= np.linspace(0, 1, fd); a[-fd:] *= np.linspace(1, 0, fd); SAMPLES[nm] = a.astype(np.float32)
    print("sfx samples loaded:", sorted(SAMPLES), flush=True)
CUES = {  # seg -> list of (fraction, name)
    1: [(0.0, "fire")], 2: [(0.0, "fire")], 3: [(0.0, "fire"), (.08, "sizzle"), (.22, "thud"), (.5, "sizzle")],
    4: [(.04, "door"), (.25, "step"), (.3, "step"), (.35, "step"), (.40, "step")], 5: [(.78, "glass")], 7: [(.24, "book"), (.28, "thud")],
    10: [(.15, "door"), (.35, "door"), (.55, "door")], 11: [(.3, "step")],
    12: [(.12, "clang"), (.2, "punch"), (.3, "punch"), (.38, "clang"), (.5, "punch"), (.6, "punch"), (.7, "punch"), (.8, "thud"), (.88, "punch")],
    13: [(.35, "phone")], 14: [(0.0, "drone")], 15: [(0.0, "drone")],
}
sfx = np.zeros(n_total, dtype=np.float32)
for sid, lst in CUES.items():
    if sid not in T_SEG: continue
    st, L = seg_start[sid], T_SEG[sid]
    for fr, name in lst:
        at = st + fr * L
        if name in SAMPLES:
            w = _tile(SAMPLES[name], L) * (.5 if name in ("fire", "drone") else 1.0) if name in ("fire", "drone") else SAMPLES[name]
            add(sfx, at, w); continue
        w = {"fire": lambda: fx_fire(L), "sizzle": fx_sizzle, "thud": lambda: fx_thud(60, .4, 1.0), "door": fx_door, "step": fx_step, "glass": fx_glass,
             "book": fx_book, "clang": fx_clang, "punch": fx_punch, "phone": fx_phone, "drone": lambda: fx_drone(L)}[name]()
        add(sfx, at, w)


def synth_bgm(kind, d):
    n = int(d * SR); out = np.zeros(n + SR, dtype=np.float32); r = np.random.RandomState(hash(kind) % 1000)
    def pl(f, du, a, dec): k = np.arange(int(du * SR)) / SR; return ((np.sin(2 * np.pi * f * k) + .35 * np.sin(4 * np.pi * f * k)) * np.exp(-k * dec) * a).astype(np.float32)
    bpm, base, mn, dec = {"A": (70, 98, [0, 3, 5, 7, 10], 2.5), "B": (66, 261.6, [0, 4, 7, 11, 12], 1.6), "C": (148, 110, [0, 3, 5, 6, 7, 10], 9)}[kind]
    st = 60 / bpm / 2
    for i in range(int(d / st)):
        a = int(i * st * SR)
        if kind == "A" and i % 8 == 0: add(out, a / SR, pl(base / 2, 2.6, .35, 1.0))
        if kind == "A" and i % 4 == 2: add(out, a / SR, fx_thud(55, .4, .5))
        if kind == "B" and r.rand() < .6: add(out, a / SR, pl(base * 2 ** (mn[r.randint(len(mn))] / 12), 1.4, .22, dec))
        if kind == "C":
            if i % 2 == 0: add(out, a / SR, fx_thud(60, .2, .6))
            add(out, a / SR, pl(base * 2 ** (mn[(i // 2) % len(mn)] / 12), .25, .18, dec))
    return out[:n]


def musicgen(prompts, secs=15):
    import torch
    from transformers import AutoProcessor, MusicgenForConditionalGeneration
    torch.set_num_threads(os.cpu_count() or 2)
    proc = AutoProcessor.from_pretrained("facebook/musicgen-small"); model = MusicgenForConditionalGeneration.from_pretrained("facebook/musicgen-small")
    res = {}
    for k, p in prompts.items():
        t0 = time.time(); inp = proc(text=[p], padding=True, return_tensors="pt")
        a = model.generate(**inp, do_sample=True, guidance_scale=3.0, max_new_tokens=int(secs * 50))[0, 0].cpu().numpy().astype(np.float32)
        sr = model.config.audio_encoder.sampling_rate
        if sr != SR: a = np.interp(np.linspace(0, len(a) - 1, int(len(a) * SR / sr)), np.arange(len(a)), a).astype(np.float32)
        res[k] = a / (np.abs(a).max() + 1e-9); print(f"musicgen {k} ok {time.time()-t0:.0f}s", flush=True)
    return res


def loop_to(a, d):
    n = int(d * SR); xf = int(1.0 * SR); out = np.zeros(n + len(a), dtype=np.float32); pos = 0
    while pos < n:
        seg = a.copy()
        if pos > 0: seg[:xf] *= np.linspace(0, 1, xf); out[pos:pos + xf] *= np.linspace(1, 0, xf)
        out[pos:pos + len(seg)] += seg; pos += len(a) - xf
    return out[:n]


MAP = {"A": [1, 2, 3, 13, 14, 15], "B": [4, 5, 6, 7, 8, 9], "C": [10, 11, 12]}
PROMPTS = {"A": "dark cinematic orchestral score with slow war drums and low strings, tense and epic, instrumental",
           "B": "soft romantic piano melody with gentle strings, emotional and slow, instrumental",
           "C": "intense fast action cinematic percussion with driving drums and aggressive strings, instrumental"}
tracks = {}
MUSIC_DIR = os.getenv("MUSIC_DIR", "")
if MUSIC_DIR and os.path.isdir(MUSIC_DIR):
    for kind in "ABC":
        fs = [f for f in os.listdir(MUSIC_DIR) if f.startswith(f"music_{kind}_")]
        if fs:
            a = load_wav(f"{MUSIC_DIR}/{fs[0]}"); a = a[:int(15 * SR)]; tracks[kind] = (a / (np.abs(a).max() + 1e-9)).astype(np.float32)
    print("reused previous music:", sorted(tracks), flush=True)
if not tracks and not FAKE and os.getenv("NO_MUSICGEN") != "1":
    try: tracks = musicgen(PROMPTS)
    except Exception as e: print("musicgen failed, using synth:", repr(e)[:200], flush=True)
bgm = np.zeros(n_total, dtype=np.float32); used = {}
for kind, ids in MAP.items():
    for sid in ids:
        if sid not in T_SEG: continue
        d = T_SEG[sid]; seg_a = loop_to(tracks[kind], d) if kind in tracks else synth_bgm(kind, d)
        fade = int(.6 * SR); seg_a = seg_a.copy(); seg_a[:fade] *= np.linspace(0, 1, fade); seg_a[-fade:] *= np.linspace(1, 0, fade)
        add(bgm, seg_start[sid], seg_a); used[kind] = "musicgen" if kind in tracks else "synth"
print("bgm source:", used, flush=True)
active = (np.abs(voice) > .02).astype(np.float32)
duck = np.convolve(active, np.ones(int(.35 * SR)) / int(.35 * SR), mode="same"); duck = np.clip(duck * 3, 0, 1)
bgm_level = .33 * (1 - .85 * duck)  # music drops to ~15% while someone speaks
if os.getenv("MUSIC_STEM"):
    _st = load_wav(os.environ["MUSIC_STEM"]); bgm = np.zeros(n_total, dtype=np.float32); bgm[:min(len(_st), n_total)] = _st[:n_total]; bgm_level = 1.0
    print("music: exact previous stem reused", flush=True)
mix = voice * .95 + bgm * bgm_level + sfx * .55
mix = mix[:int(TOTAL * SR)]; mix = mix / max(1.0, np.abs(mix).max() / .93)
save_wav(f"{OUT}/mix_raw.wav", mix)
sh(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{OUT}/mix_raw.wav", "-af", "loudnorm=I=-16:TP=-1.5:LRA=9", "-ar", "44100", f"{OUT}/mix.wav"])

# ------------------------------------------------------------------ 6. final
final = f"{OUT}/Episode_01_Commander_Ghazi_ZoomSync_FullHD.mp4"
sh(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{OUT}/video_only.mp4", "-i", f"{OUT}/mix.wav", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-shortest", final])
vd, ad = dur(final), TOTAL
print(f"DONE {final}  video {vd:.2f}s  audio plan {ad:.2f}s  diff {abs(vd-ad):.2f}s", flush=True)
