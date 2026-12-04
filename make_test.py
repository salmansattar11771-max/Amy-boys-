#!/usr/bin/env python3
"""20-second test: one character, jungle, lip-sync from audio, music + SFX, reference-style cuts."""
import asyncio
import math
import os
import subprocess
import sys
import wave

import numpy as np
import cairosvg

import toon

FPS, SR = 25, 44100
OUT = "out"
SCALE = float(os.getenv("RSCALE", "1.0"))  # render scale (1.0 = 1280x720)
FAKE = os.getenv("FAKE_TTS") == "1"
os.makedirs(OUT, exist_ok=True)

LINES = [
    "دوستو! آج ہم سب سندر جنگل میں پکنک پر چلیں گے!",
    "راستے میں مٹھائی بھی ہو گی، اور ڈھیر ساری مستی بھی!",
    "چلو چلو، سب میرے پیچھے آؤ!",
]
VOICE = ("ur-PK-AsadNeural", "+22Hz", "+5%")


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        print(r.stderr[-1500:])
        raise SystemExit("failed: " + cmd[0])
    return r.stdout


def read_wav(path):
    sh(["ffmpeg", "-y", "-loglevel", "error", "-i", path, "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le", path + ".wav"])
    with wave.open(path + ".wav") as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768


def write_wav(path, x, stereo=False):
    x = np.clip(x, -1, 1)
    with wave.open(path, "wb") as w:
        w.setnchannels(2 if stereo else 1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((x * 32767).astype(np.int16).tobytes())


def make_voice(i, text):
    p = f"{OUT}/line{i}.mp3"
    if FAKE:
        n = int(SR * (2.2 + 0.4 * i)); t = np.arange(n) / SR
        env = (np.sin(t * 9) ** 2) * (np.sin(np.pi * t / t[-1]) ** 0.5)
        write_wav(p + ".wav", np.sin(2 * math.pi * 180 * t) * env * 0.6)
        return read_fake(p + ".wav")
    import edge_tts
    voice, pitch, rate = VOICE
    for k in range(4):
        try:
            asyncio.run(edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).save(p))
            if os.path.getsize(p) > 2000:
                break
        except Exception as e:
            print("tts retry", e)
    return read_wav(p)


def read_fake(p):
    with wave.open(p) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768


# ---------------------------------------------------------------- timeline
voices = [make_voice(i, t) for i, t in enumerate(LINES)]
durs = [len(v) / SR for v in voices]
PAD_A, PAD_B, PAD_C = 0.7, 0.6, 0.8
shots = [  # name, start, length
    ("A", 0.0, durs[0] + PAD_A + 0.6),
    ("B", 0.0, durs[1] + PAD_B + 0.6),
    ("C", 0.0, durs[2] + PAD_C + 0.8),
]
t0 = 0.0
starts = []
for i, (n, _, ln) in enumerate(shots):
    starts.append(t0 + (PAD_A, PAD_B, PAD_C)[i] * 0.5)
    shots[i] = (n, t0, ln)
    t0 += ln
TOTAL = t0
N = int(TOTAL * FPS)
print(f"total {TOTAL:.1f}s, {N} frames, shots {[(s[0], round(s[1],1), round(s[2],1)) for s in shots]}", flush=True)

voice = np.zeros(int(TOTAL * SR) + SR)
for st, v in zip(starts, voices):
    a = int(st * SR); voice[a:a + len(v)] += v

# ---------------------------------------------------------------- lip-sync (amplitude -> mouth shape)
hop = SR // FPS
env = np.array([np.sqrt(np.mean(voice[i * hop:(i + 1) * hop] ** 2) + 1e-12) for i in range(N)])
ref = np.percentile(env[env > 1e-3], 90) if (env > 1e-3).any() else 1.0
lv = np.clip(env / ref, 0, 1.5)
sm = np.convolve(lv, [0.25, 0.5, 0.25], mode="same")


def mouth_shape(i):
    v = sm[i]
    if v < 0.10: return 0
    if v < 0.32: return 1
    if v < 0.62: return 2 if (i // 3) % 2 else 3
    return 3


# ---------------------------------------------------------------- audio: music + sfx
def music(total):
    n = int(total * SR); t = np.arange(n) / SR
    bpm = 118; beat = 60 / bpm
    out = np.zeros(n)
    scale = [0, 2, 4, 7, 9, 12, 14, 16]  # C major pentatonic
    rnd = np.random.RandomState(4)
    base = 261.63
    def pluck(f, dur, amp):
        k = np.arange(int(dur * SR)) / SR
        w = (np.sin(2 * np.pi * f * k) + 0.4 * np.sin(2 * np.pi * 2 * f * k) + 0.15 * np.sin(2 * np.pi * 3 * f * k)) * np.exp(-k * 7)
        return w * amp
    step = beat / 2
    for i in range(int(total / step)):
        a = int(i * step * SR)
        if i % 8 in (0, 1, 3, 4, 6) or rnd.rand() < 0.35:
            f = base * 2 ** (scale[rnd.randint(0, len(scale))] / 12)
            w = pluck(f, 0.5, 0.22); out[a:a + len(w)] += w[:max(0, min(len(w), n - a))]
        if i % 2 == 0:  # bass
            w = pluck(base / 2 * 2 ** ([0, 7, 9, 5][(i // 8) % 4] / 12), 0.45, 0.30)
            out[a:a + len(w)] += w[:max(0, min(len(w), n - a))]
        if i % 2 == 1:  # shaker
            k = int(0.06 * SR); w = rnd.randn(k) * np.exp(-np.arange(k) / (SR * 0.012)) * 0.05
            out[a:a + k] += w[:max(0, min(k, n - a))]
    return out / (np.abs(out).max() + 1e-9) * 0.55


def whoosh(dur=0.35):
    k = int(dur * SR); rnd = np.random.RandomState(1)
    x = rnd.randn(k); y = np.zeros(k); lp = 0.0
    for i in range(k):  # sweeping low-pass
        a = 0.02 + 0.5 * math.sin(math.pi * i / k)
        lp += a * (x[i] - lp); y[i] = lp
    return y / (np.abs(y).max() + 1e-9) * np.sin(np.pi * np.arange(k) / k) * 0.7


def thump():
    k = int(0.12 * SR); t = np.arange(k) / SR
    return np.sin(2 * np.pi * 85 * t * (1 - 3 * t)) * np.exp(-t * 28) * 0.8


sfx = np.zeros(len(voice))
for n_, st, ln in shots[1:]:  # whoosh at each cut
    a = int((st - 0.08) * SR); w = whoosh(); sfx[a:a + len(w)] += w
for n_, st, ln in shots:
    if n_ in ("A", "C"):  # footsteps while walking
        k = 0
        while k * 0.5 < ln - 0.3:
            a = int((st + 0.1 + k * 0.5) * SR); w = thump() * 0.5
            sfx[a:a + len(w)] += w[:max(0, min(len(w), len(sfx) - a))]; k += 1
mus = np.zeros(len(voice)); m = music(TOTAL); mus[:len(m)] = m
# duck music under voice
duck = np.convolve((np.abs(voice) > 0.02).astype(np.float32), np.ones(int(0.25 * SR)) / int(0.25 * SR), mode="same")
mus *= (1 - 0.6 * np.clip(duck * 3, 0, 1))
mix = voice * 0.95 + mus * 0.42 + sfx * 0.35
mix = mix / max(1.0, np.abs(mix).max() / 0.92)
write_wav(f"{OUT}/mix.wav", mix)

# ---------------------------------------------------------------- render frames
vf = ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS), "-i", "-",
      "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", f"{OUT}/video_only.mp4"]
pipe = subprocess.Popen(vf, stdin=subprocess.PIPE)
pan_end_A = shots[0][2] * 140
for i in range(N):
    t = i / FPS
    shot = next(s for s in shots if s[1] <= t < s[1] + s[2] + 1e-6) if t < TOTAL else shots[-1]
    name, st, ln = shot
    local = t - st
    blink = (i % 70) in (0, 1, 2)
    ms = mouth_shape(i)
    if name == "A":
        pan = t * 140
        cam = (1.0, 640, 360)
        items = [toon.chotu(560, 650, 1.0, ms, blink, abs(math.sin(t * 7)) * 5, t * 7, True)]
    elif name == "B":
        pan = pan_end_A
        sc = 2.1 + 0.05 * local
        cam = (sc, 640, 292)
        items = [toon.chotu(640, 650, 1.0, ms, blink, math.sin(t * 5) * 2 + (3 if ms >= 2 else 0), 0, False, False, (0.2, 0.0))]
    else:
        pan = pan_end_A + local * 140
        sc = 1.0 + 0.18 * (local / ln)
        cam = (sc, 600, 400 - 30 * (local / ln))
        items = [toon.chotu(600, 650, 1.0, ms, blink, abs(math.sin(t * 7)) * 5, t * 7, True, True)]
    svg = toon.scene_svg(cam, pan, t, items)
    png = cairosvg.svg2png(bytestring=svg.encode(), output_width=int(toon.W * SCALE), output_height=int(toon.H * SCALE))
    pipe.stdin.write(png)
    if i == 40 or i == 220 or i == N - 20:
        open(f"{OUT}/frame{i}.png", "wb").write(png)
pipe.stdin.close(); pipe.wait()

sh(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{OUT}/video_only.mp4", "-i", f"{OUT}/mix.wav",
    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", f"{OUT}/test_16x9.mp4"])
# reel version: same 16:9 picture letterboxed inside 9:16, like the reference video
sh(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{OUT}/test_16x9.mp4",
    "-vf", "scale=1080:608,pad=1080:1920:0:656:color=0x0b1a24", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
    "-pix_fmt", "yuv420p", "-c:a", "copy", f"{OUT}/test_reel.mp4"])
print("DONE", f"{TOTAL:.1f}s")
