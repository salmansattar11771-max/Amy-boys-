#!/usr/bin/env python3
"""Urdu cartoon pipeline: story.json -> out/final.mp4 (vertical 9:16).

Per scene: Urdu voice (edge-tts, one voice per character) + image
(pollinations.ai, with fallback images) + slow zoom + Urdu subtitle (libass).
"""
import asyncio
import json
import os
import subprocess
import sys
import time
import urllib.parse

import requests

W, H, FPS = int(os.getenv("VW", 1080)), int(os.getenv("VH", 1920)), 25
OUT = "out"
SC = f"{OUT}/scenes"
GAP = 0.45  # silence after each line, seconds

# voice, pitch, rate  (edge-tts Urdu voices)
VOICES = {
    "chotu": ("ur-PK-AsadNeural", "+28Hz", "+6%"),
    "bheem": ("ur-PK-AsadNeural", "-6Hz", "+0%"),
    "nar": ("ur-PK-AsadNeural", "+0Hz", "+0%"),
    "billo": ("ur-PK-UzmaNeural", "+32Hz", "+8%"),
    "dadi": ("ur-PK-UzmaNeural", "-14Hz", "-10%"),
    "girl": ("ur-PK-UzmaNeural", "+20Hz", "+4%"),
    "sher": ("ur-PK-AsadNeural", "-18Hz", "-6%"),
    "jadugar": ("ur-PK-AsadNeural", "-28Hz", "-10%"),
}


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(" ".join(cmd)[:300])
        print(r.stderr[-1500:])
        raise SystemExit(f"command failed: {cmd[0]}")
    return r.stdout


def duration(path):
    out = sh(["ffprobe", "-v", "error", "-show_entries", "format=duration",
              "-of", "default=nw=1:nk=1", path])
    return float(out.strip())


async def tts(text, who, path):
    import edge_tts
    voice, pitch, rate = VOICES.get(who, VOICES["nar"])
    last = None
    for i in range(4):
        try:
            await edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).save(path)
            if os.path.getsize(path) > 2000:
                return
        except Exception as e:  # network hiccup, retry
            last = e
            await asyncio.sleep(2 + i * 2)
    raise SystemExit(f"TTS failed for '{text[:30]}': {last}")


def good_image(path):
    try:
        return os.path.getsize(path) > 8000
    except OSError:
        return False


def fetch_image(prompt, seed, path, fallbacks, idx):
    q = urllib.parse.quote(prompt[:900])
    url = (f"https://image.pollinations.ai/prompt/{q}?width=768&height=1344"
           f"&seed={seed}&nologo=true&model=flux")
    for i in range(4):
        try:
            r = requests.get(url, timeout=120)
            ct = r.headers.get("content-type", "")
            if r.status_code == 200 and ct.startswith("image"):
                open(path, "wb").write(r.content)
                if good_image(path):
                    return "generated"
        except Exception as e:
            print("image retry", i, e)
        time.sleep(8 + i * 6)
    if fallbacks:
        u = fallbacks[idx % len(fallbacks)]
        r = requests.get(u, timeout=60)
        open(path, "wb").write(r.content)
        if good_image(path):
            return "fallback"
    # last resort: plain colour card
    sh(["ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c=0x2f9e44:s={W}x{H}",
        "-frames:v", "1", path])
    return "colour"


def ass_time(t):
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def write_ass(path, text, dur, who):
    color = {"billo": "&H0066E0FF", "dadi": "&H00B0FFB0", "sher": "&H0066CCFF", "jadugar": "&H00FF99FF"}.get(who, "&H00FFFFFF")
    fs = int(H * 0.034)
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Default,Noto Naskh Arabic,{fs},{color},&H000000FF,&H00000000,&H96000000,1,0,0,0,100,100,0,0,3,6,0,2,60,60,{int(H*0.09)},1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    line = f"Dialogue: 0,{ass_time(0.05)},{ass_time(dur)},Default,,0,0,0,,{text}\n"
    open(path, "w", encoding="utf-8").write(head + line)


def render_scene(i, img, audio, text, who, out_mp4):
    dur = duration(audio) + GAP
    ass = f"{SC}/s{i:03d}.ass"
    write_ass(ass, text, dur, who)
    frames = int(dur * FPS) + 2
    if i % 2 == 0:
        z = "min(1+0.0007*on,1.14)"
    else:
        z = "max(1.14-0.0007*on,1.0)"
    pw, ph = int(W * 1.2) // 2 * 2, int(H * 1.2) // 2 * 2
    vf = (f"scale={pw}:{ph}:force_original_aspect_ratio=increase,crop={pw}:{ph},"
          f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS},"
          f"ass={ass},format=yuv420p")
    sh(["ffmpeg", "-y", "-loop", "1", "-framerate", str(FPS), "-i", img, "-i", audio,
        "-vf", vf, "-af", "apad,aresample=44100", "-t", f"{dur:.2f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-r", str(FPS),
        "-c:a", "aac", "-b:a", "160k", "-ac", "2", out_mp4])
    return dur


def main():
    story_file = sys.argv[1] if len(sys.argv) > 1 else "story_test.json"
    story = json.load(open(story_file, encoding="utf-8"))
    os.makedirs(SC, exist_ok=True)
    chars = story.get("characters", {})
    style = story.get("style", "")
    fb = story.get("fallback_images", [])
    base_seed = int(story.get("seed", 7))
    clips, total = [], 0.0

    for i, s in enumerate(story["scenes"]):
        who, text = s["who"], s["text"]
        cdesc = " ".join(chars[c] + "." for c in s.get("chars", []) if c in chars)
        prompt = f"{style}. {cdesc} {s['visual']}"
        img = f"{SC}/s{i:03d}.jpg"
        wav = f"{SC}/s{i:03d}.mp3"
        mp4 = f"{SC}/s{i:03d}.mp4"
        how = fetch_image(prompt, base_seed + i, img, fb, i)
        asyncio.run(tts(text, who, wav))
        d = render_scene(i, img, wav, text, who, mp4)
        total += d
        clips.append(mp4)
        print(f"scene {i + 1}/{len(story['scenes'])} ok  image={how}  {d:.1f}s  total={total:.0f}s", flush=True)

    lst = f"{OUT}/list.txt"
    open(lst, "w").write("".join(f"file '{os.path.abspath(c)}'\n" for c in clips))
    final = f"{OUT}/final.mp4"
    sh(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", final])
    print(f"DONE {final} {duration(final):.1f}s")


if __name__ == "__main__":
    main()
