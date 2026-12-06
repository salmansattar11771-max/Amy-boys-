"""6 locked character reference portraits (+ kontext identity-lock test scenes)."""
import io, os, sys, time, urllib.parse
import requests
from PIL import Image
sys.path.insert(0, os.path.dirname(__file__))
os.makedirs("refs", exist_ok=True); os.makedirs("out/tests", exist_ok=True)
STUDIO = "professional studio portrait photograph, front facing, neutral calm expression, looking at camera, soft even lighting, plain light grey background, sharp focus, head and shoulders, 85mm lens"
REFS = {
 "char_01_ghazi_age12": "a 12 year old Pakistani boy, short black hair, clear fearless dark eyes, sweating forehead, plain white cotton kurta",
 "char_02_baba_sher_dil": "an elderly Pakistani grandfather around 70, long white beard, weathered face with deep lines, stern eyes, brown wool shawl and turban",
 "char_03_commander_ghazi": "a 22 year old handsome Pakistani man, fair glowing complexion, short black hair, sharp deep dark eyes, strong jawline, black shirt",
 "char_04_mahnoor": "a beautiful stylish Pakistani university girl, long wavy brown hair, elegant makeup, intense dark eyes, fashionable dress",
 "char_05_zarmeena": "a beautiful graceful Pakistani girl, long straight black hair, white dupatta, light blue dress, gentle intelligent eyes",
 "char_06_gangster": "a rough menacing Pakistani gangster, stubble, short hair, scar on cheek, dark clothes, hard stare",
}
log = []
def get(url, path, tries=6):
    for i in range(tries):
        try:
            r = requests.get(url, timeout=200)
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("image") and len(r.content) > 8000:
                im = Image.open(io.BytesIO(r.content)).convert("RGB"); w, h = im.size
                im.crop((0, 0, w, int(h * .93))).save(path, quality=95); return True
            log.append(f"{os.path.basename(path)} http {r.status_code}")
        except Exception as e:
            log.append(f"{os.path.basename(path)} err {repr(e)[:80]}")
        time.sleep(10 + i * 10)
    return False
q = urllib.parse.quote
for i, (name, desc) in enumerate(REFS.items()):
    ok = get(f"https://image.pollinations.ai/prompt/{q(STUDIO + '. ' + desc)}?width=1024&height=1024&seed={500+i}&nologo=true&model=flux", f"refs/{name}.jpg")
    print("ref", name, ok, flush=True); time.sleep(5)
open("out/chars6.log", "w").write("\n".join(log))
print("LOG", log[-8:], flush=True)
