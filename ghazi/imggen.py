"""Scene images (FLUX via free API), patient with rate limits. usage: imggen.py START END  (1-based clip numbers, inclusive)"""
import io, os, sys, time, urllib.parse, requests
from PIL import Image
sys.path.insert(0, os.path.dirname(__file__))
import story as S
a, b = int(sys.argv[1]), int(sys.argv[2])
DESC = {
 "c1": "a 12 year old Pakistani boy, short black hair, clear fearless dark eyes, plain white cotton kurta",
 "c2": "an elderly Pakistani grandfather around 70, long white beard, weathered face with deep lines, stern eyes, brown wool shawl and turban",
 "c3": "a 22 year old handsome Pakistani man, fair glowing complexion, short black hair, sharp deep dark eyes, strong jawline, black shirt",
 "c4": "a beautiful stylish Pakistani university girl, long wavy brown hair, elegant makeup, intense dark eyes, fashionable dress",
 "c5": "a beautiful graceful Pakistani girl, long straight black hair, white dupatta, light blue dress, gentle intelligent eyes",
 "c6": "rough menacing Pakistani gangsters, stubble, dark clothes, holding heavy iron rods",
}
os.makedirs("out/img", exist_ok=True)
jobs, c = [], 0
for seg in S.SEGS:
    for k in range(seg[4]):
        c += 1
        cd = " ".join(DESC[x] + "." for x in seg[6][:2])
        jobs.append((c, f"{S.STYLE}. {seg[7]}. {cd} {S.SHOTS[k % len(S.SHOTS)]}."))
ok = fail = 0; log = []
for clip, prompt in jobs:
    if not (a <= clip <= b): continue
    path = f"out/img/{clip:03d}.jpg"
    url = f"https://image.pollinations.ai/prompt/{urllib.parse.quote(prompt[:1400])}?width=1344&height=768&seed={3000+clip}&nologo=true&model=flux"
    done = False
    for t in range(14):
        try:
            r = requests.get(url, timeout=240)
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("image") and len(r.content) > 8000:
                im = Image.open(io.BytesIO(r.content)).convert("RGB"); w, h = im.size; im.crop((0, 0, w, int(h * .93))).save(path, quality=95); done = True; break
            log.append(f"{clip} http {r.status_code}")
        except Exception as e:
            log.append(f"{clip} err {repr(e)[:60]}")
        time.sleep(min(20 + t * 12, 120))
    ok += done; fail += (not done); print(f"clip {clip} {'ok' if done else 'FAILED'} (ok {ok}, failed {fail})", flush=True)
    time.sleep(3)
open(f"out/imggen_{a}_{b}.log", "w").write("\n".join(log[-60:]))
print("DONE", ok, "ok", fail, "failed", flush=True)
