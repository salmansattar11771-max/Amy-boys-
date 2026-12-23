"""Episode 2: audio only. Episode 1 voices (no tashkeel), Episode 1 music, AI SFX."""
import asyncio, os, subprocess, numpy as np, edge_tts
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

async def tts():
    sem = asyncio.Semaphore(3)
    async def one(i, who, text):
        v, pitch, rate = V[who]; p = f"out/v/{i:03d}.mp3"
        async with sem:
            for k in range(6):
                try:
                    await edge_tts.Communicate(text, v, rate=rate, pitch=pitch).save(p)
                    if os.path.getsize(p) > 3000: return
                except Exception as e:
                    print("retry", i, e); await asyncio.sleep(3 + k * 2)
        raise SystemExit(f"tts failed line {i}")
    await asyncio.gather(*[one(i, *l.split("|", 1)) for i, l in enumerate(items) if l[0] not in "@!"])
asyncio.run(tts())

music = {k: load(f"in/{k}.mp3") for k in "ABC"}
voice, sfx, marks, t, pending, n = [], [], [], 1.5, 0.0, 0
for i, l in enumerate(items):
    if l[0] == "@":
        t += 1.2; marks.append((t - 1.2, l[1]))
        for name in l.split()[1:]: sfx.append((t - 1.0, name))
    elif l[0] == "!":
        name = l[1:]; sfx.append((t, name)); t += {"phone": 2.5, "clang": .6, "punch": .5, "thud": .9}.get(name, .9)
    else:
        a = load(f"out/v/{i:03d}.mp3"); voice.append((t, a)); t += len(a) / SR + .45; n += 1
total = t + 4; N = int(total * SR)

def add(buf, at, a):
    s = int(at * SR); e = min(N, s + len(a))
    if e > s: buf[s:e] += a[:e - s]

vb = np.zeros(N, np.float32); fx = vb.copy(); bg = vb.copy()
for at, a in voice: add(vb, at, a)
for at, name in sfx: add(fx, at, load(f"in/{name}.mp3") * (.35 if name == "drone" else .55))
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
print(f"lines {n}, sfx {len(sfx)}, duration {dur:.1f}s ({int(dur//60)}:{int(dur%60):02d})")
