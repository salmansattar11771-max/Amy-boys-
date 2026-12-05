"""Runs on the GitHub runner: narration (edge-tts) + clips/images -> final reel."""
import asyncio, json, os, subprocess, sys, wave, math
import numpy as np
SR = 44100
story = json.load(open("story_real.json")); K = sys.argv[1] if len(sys.argv) > 1 else "kout"
os.makedirs("out/parts", exist_ok=True)
def sh(c):
    r = subprocess.run(c, capture_output=True, text=True)
    if r.returncode: print(r.stderr[-1200:]); raise SystemExit("fail " + c[0])
    return r.stdout
def dur(p): return float(sh(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", p]).strip())
async def tts_all():
    import edge_tts
    for i, sc in enumerate(story["scenes"]):
        for k in range(4):
            try:
                await edge_tts.Communicate(sc["text"], "ur-PK-AsadNeural", rate="-3%", pitch="+0Hz").save(f"out/parts/n{i:02d}.mp3"); break
            except Exception as e: print("retry", e); await asyncio.sleep(3)
asyncio.run(tts_all())
parts, used = [], []
for i, sc in enumerate(story["scenes"]):
    n = f"out/parts/n{i:02d}.mp3"; d = dur(n) + 0.5
    clip, img = f"{K}/clips/s{i:02d}.mp4", f"{K}/images/s{i:02d}.png"
    o = f"out/parts/s{i:02d}.mp4"
    if os.path.exists(clip):
        vf = f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,tpad=stop_mode=clone:stop_duration=12,trim=duration={d:.2f},setpts=PTS-STARTPTS,fps=25,format=yuv420p"
        inp = ["-i", clip]; used.append("clip")
    elif os.path.exists(img):
        vf = f"scale=2160:3840,zoompan=z='min(1+0.0006*on,1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=25,trim=duration={d:.2f},format=yuv420p"
        inp = ["-loop", "1", "-framerate", "25", "-i", img]; used.append("image")
    else:
        print("missing scene", i); continue
    sh(["ffmpeg", "-y", "-loglevel", "error"] + inp + ["-i", n, "-vf", vf, "-af", "apad,aresample=44100", "-t", f"{d:.2f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-r", "25", "-c:a", "aac", "-b:a", "160k", "-ac", "2", o]); parts.append(o)
open("out/list.txt", "w").write("".join(f"file '{os.path.abspath(p)}'\n" for p in parts))
sh(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "out/list.txt", "-c", "copy", "out/nomusic.mp4"])
T = dur("out/nomusic.mp4"); n = int(T * SR); out = np.zeros(n + SR, dtype=np.float32); rnd = np.random.RandomState(3)
def pluck(f, d, a, dec=7):
    k = np.arange(int(d * SR)) / SR; return ((np.sin(2*np.pi*f*k) + .4*np.sin(4*np.pi*f*k)) * np.exp(-k*dec) * a).astype(np.float32)
step = 60 / 112 / 2
for i in range(int(T / step)):
    a = int(i * step * SR)
    if rnd.rand() < .5 or i % 8 == 0:
        w = pluck(261.63 * 2 ** ([0,2,4,7,9,12][rnd.randint(6)] / 12), .5, .2); out[a:a+len(w)] += w[:max(0, min(len(w), len(out)-a))]
    if i % 2 == 0:
        w = pluck(130.8 * 2 ** ([0,7,9,5][(i//8)%4] / 12), .45, .3); out[a:a+len(w)] += w[:max(0, min(len(w), len(out)-a))]
out = out[:n] / (np.abs(out).max() + 1e-9) * .5
with wave.open("out/music.wav", "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((out * 32767).astype(np.int16).tobytes())
sh(["ffmpeg", "-y", "-loglevel", "error", "-i", "out/nomusic.mp4", "-i", "out/music.wav", "-filter_complex",
    "[1:a]volume=0.22[m];[0:a][m]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-16:TP=-1.5[a]", "-map", "0:v", "-map", "[a]",
    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "out/final_real.mp4"])
print("DONE", round(T, 1), "s; scenes:", used)
