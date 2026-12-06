"""After refs are committed: test identity lock with FLUX Kontext (reference image -> new scene)."""
import io, os, sys, time, urllib.parse, requests
from PIL import Image
repo = os.environ["REPO"]; q = urllib.parse.quote
RAW = f"https://raw.githubusercontent.com/{repo}/main/refs/"
TESTS = [("char_03_commander_ghazi", "Place this exact same man in a luxury university campus entrance in golden evening light, stepping out of a black car, full upper body, cinematic photo, 16:9"),
         ("char_05_zarmeena", "Place this exact same girl in a college hallway holding books, surprised, soft romantic light, cinematic photo, 16:9"),
         ("char_03_commander_ghazi", "Place this exact same man standing calmly on a dark night street at a fight, black cars with headlights behind, cinematic photo, 16:9"),
         ("char_02_baba_sher_dil", "Place this exact same elderly man by firelight in an ancient mountain courtyard speaking sternly, cinematic photo, 16:9")]
log = []
for i, (ref, p) in enumerate(TESTS):
    url = f"https://image.pollinations.ai/prompt/{q(p)}?model=kontext&image={q(RAW + ref + '.jpg')}&width=1344&height=768&seed={900+i}&nologo=true"
    for t in range(5):
        try:
            r = requests.get(url, timeout=240)
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("image") and len(r.content) > 8000:
                im = Image.open(io.BytesIO(r.content)).convert("RGB"); w, h = im.size; im.crop((0, 0, w, int(h * .93))).save(f"out/tests/kontext_{i+1}_{ref}.jpg", quality=92); print("test", i + 1, "ok", flush=True); break
            log.append(f"test{i+1} http {r.status_code}")
        except Exception as e:
            log.append(f"test{i+1} err {repr(e)[:80]}")
        time.sleep(12 + t * 10)
open("out/ktest.log", "w").write("\n".join(log)); print("KLOG", log[-6:], flush=True)
