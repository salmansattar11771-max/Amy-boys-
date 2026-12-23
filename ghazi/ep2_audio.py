"""Episode 2: audio only. Episode 1 voices (no tashkeel), Episode 1 music, AI SFX."""
import asyncio, os, re, subprocess, numpy as np, edge_tts
SR = 44100
V = {"N": ("ur-PK-AsadNeural", "-2Hz", "-6%"), "D": ("ur-PK-AsadNeural", "-18Hz", "-12%"),
     "G": ("ur-PK-AsadNeural", "-10Hz", "-8%"), "K": ("ur-PK-AsadNeural", "-24Hz", "+0%"),
     "M": ("ur-PK-UzmaNeural", "+4Hz", "+3%"), "R": ("ur-PK-UzmaNeural", "+12Hz", "+0%"),
     "S": ("ur-PK-UzmaNeural", "-8Hz", "+2%"), "Z": ("ur-PK-UzmaNeural", "-3Hz", "-7%")}
os.makedirs("out/v", exist_ok=True)
items = [l.strip() for l in open("ghazi/ep2.txt", encoding="utf-8") if l.strip()]

def load(p):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", p, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).copy()

PAUSE = {"۔": .75, "؟": .8, "!": .65, "؛": .5, ":": .45, "…": .8}
def chunks(text):
    """split into (kind, value): spoken clause or {sound}"""
    out = []
    for part in re.split(r"(\{[^}]*\})", text):
        if part.startswith("{"): out.append(("s", part[1:-1])); continue
        for c in re.findall(r"[^۔؟!؛:…]+[۔؟!؛:…\'\"]*|[۔؟!؛:…]+", part):
            if re.search(r"\w", c): out.append(("t", c.strip()))
    return out
plan = []
for l in items:
    if l[0] == "@": plan.append(("@", l))
    elif l[0] == "{": plan.append(("s", l[1:-1]))
    else:
        who, text = l.split("|", 1)
        for k, v in chunks(text): plan.append((k, v) if k == "s" else ("t", v, who))
        plan.append(("gap",))

async def tts():
    sem = asyncio.Semaphore(4)
    async def one(i, text, who):
        v, pitch, rate = V[who]; p = f"out/v/{i:03d}.mp3"
        vol = "+0%"
        if "!" in text:  # exclamation: a little higher and louder
            pitch = f"{int(pitch[:-2]) + 4:+d}Hz"; vol = "+12%"
        async with sem:
            for k in range(6):
                try:
                    await edge_tts.Communicate(text, v, rate=rate, pitch=pitch, volume=vol).save(p)
                    if os.path.getsize(p) > 2000: return
                except Exception as e:
                    print("retry", i, e); await asyncio.sleep(3 + k * 2)
        raise SystemExit(f"tts failed: {text}")
    await asyncio.gather(*[one(i, x[1], x[2]) for i, x in enumerate(plan) if x[0] == "t"])
asyncio.run(tts())

def trim(a):
    loud = np.flatnonzero(np.abs(a) > .008)
    return a[max(0, loud[0] - 800):loud[-1] + 2000] if len(loud) else a
def snd(n):
    return load(f"in/{n}.wav" if os.path.exists(f"in/{n}.wav") else f"in/{n}.mp3")
AMB = ("wind", "birds", "campus", "library")
music = {k: load(f"in/{k}.mp3") for k in "ABC"}
voice, sfx, marks, ambs, t, n = [], [], [], [], 1.5, 0
for i, x in enumerate(plan):
    if x[0] == "@":
        t += 1.5; marks.append((t - 1.5, x[1][1])); ambs.append((t - 1.5, "none"))
        for name in x[1].split()[1:]: sfx.append((t - 1.2, name))
    elif x[0] == "s":
        if x[1].startswith("amb:"): ambs.append((t, x[1][4:]))
        else:
            sfx.append((t, x[1])); t += {"phone": 3.0, "knock": 2.0, "brakes": 2.0, "engine": 1.8, "cut": 1.8, "door": 1.0, "step": .9}.get(x[1], .8)
    elif x[0] == "gap": t += .25
    else:
        a = trim(load(f"out/v/{i:03d}.mp3")); voice.append((t, a)); n += 1
        end = x[1].rstrip("'\" ")[-1]
        if "…" in x[1][-3:]: end = "…"
        t += len(a) / SR + PAUSE.get(end, .2)
total = t + 4; N = int(total * SR)

def add(buf, at, a):
    s = int(at * SR); e = min(N, s + len(a))
    if e > s: buf[s:e] += a[:e - s]

vb = np.zeros(N, np.float32); fx = vb.copy(); bg = vb.copy()
for at, a in voice: add(vb, at, a)
for at, name in sfx:
    a = snd(name); a = a / (np.abs(a).max() + 1e-9) * (.35 if name == "drone" else .6); add(fx, at, a.astype(np.float32))
for j, (at, name) in enumerate(ambs):
    if name == "none": continue
    end = ambs[j + 1][0] if j + 1 < len(ambs) else total
    a = snd(name); a = a / (np.abs(a).max() + 1e-9)
    L = int((end - at) * SR); a = np.tile(a, L // len(a) + 1)[:L].astype(np.float32)
    r = min(2 * SR, L // 2); ramp = np.linspace(0, 1, r, dtype=np.float32); a[:r] *= ramp; a[-r:] *= ramp[::-1]
    add(fx, at, a * .09)
fade = 3 * SR
for j, (at, k) in enumerate(marks):
    end = marks[j + 1][0] if j + 1 < len(marks) else total
    L = int((end - at) * SR) + fade
    m = music[k] / (np.abs(music[k]).max() + 1e-9); x = min(SR, len(m) // 4)
    loop = m.copy()
    while len(loop) < L:  # crossfaded loop, no clicks
        r = np.linspace(0, 1, x, dtype=np.float32)
        loop = np.concatenate([loop[:-x], loop[-x:] * (1 - r) + m[:x] * r, m[x:]])
    seg = loop[:L].copy(); r = np.linspace(0, 1, fade, dtype=np.float32)
    seg[:fade] *= r; seg[-fade:] *= r[::-1]
    add(bg, at, seg)
# ducking: music drops while someone speaks
win = SR // 10
env = np.repeat(np.sqrt([np.mean(vb[i:i + win] ** 2) for i in range(0, N, win)]), win)[:N]
on = np.minimum(env / .03, 1).astype(np.float32)
on = np.convolve(on[::win], np.ones(7) / 7, "same"); on = np.repeat(on, win)[:N]
mix = vb * .95 + fx * .55 + bg * (.33 * (1 - .75 * on)).astype(np.float32)
mix = (mix / max(1.0, np.abs(mix).max() / .95)).astype(np.float32)
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-",
                "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", str(SR), "-b:a", "192k", "out/Episode_02_Ghazi_full_audio.mp3"], input=mix.tobytes(), check=True)
dur = len(load("out/Episode_02_Ghazi_full_audio.mp3")) / SR
print(f"clauses {n}, sfx {len(sfx)}, ambiences {sum(a[1] != 'none' for a in ambs)}, duration {dur:.1f}s ({int(dur//60)}:{int(dur%60):02d})")
