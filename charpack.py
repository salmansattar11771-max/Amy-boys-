"""Make candidate character images (flux text + kontext from reference), cut out backgrounds."""
import os, time, urllib.parse, requests, io
from PIL import Image

STYLE = ("high quality 3D animated Indian kids cartoon in the style of Chhota Bheem, vivid colors, "
         "single character, FULL BODY head to toe, standing straight, front view, arms relaxed, "
         "empty hands, plain flat light grey studio background, no other objects")
CH = {
 "chotu": "Chotu, a cheerful 8 year old desi boy, big round eyes, spiky black hair, red kurta, white shalwar, bare feet, small gold bracelet",
 "billo": "Billo, a cute girl cat standing on two legs like a cartoon character, orange and white fur, big green eyes, pink bow on head, small pink dress, long fluffy tail, cat face and cat ears, whiskers",
 "dadi": "Dadi, a kind elderly desi grandmother, white hair in a bun, green saree, round glasses, gentle smile",
 "sher": "Raja Sher, a big friendly golden lion standing on two legs like a cartoon king, majestic mane, small gold crown, red cape",
 "jadugar": "Kaala Jadugar, a tall wizard in a dark purple robe and pointed hat, long grey beard, glowing purple staff",
}
REF = {
 "chotu": "https://ai-thumbnails.s3.amazonaws.com/editor/5a26616b-fbf6-492c-96ce-c08abcb0b3cf/427d46da-0657-4491-82d5-1c07573222e1.jpeg",
 "billo": "https://ai-thumbnails.s3.amazonaws.com/editor/5a26616b-fbf6-492c-96ce-c08abcb0b3cf/5098f381-f135-46ac-9646-1fc5564c3d47.jpeg",
}
os.makedirs("chars/raw", exist_ok=True); os.makedirs("chars/cut", exist_ok=True)

def get(url, path):
    for i in range(4):
        try:
            r = requests.get(url, timeout=150)
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("image") and len(r.content) > 8000:
                open(path, "wb").write(r.content); return True
        except Exception as e:
            print("retry", e)
        time.sleep(8 + 6 * i)
    return False

def q(s): return urllib.parse.quote(s)

for name, desc in CH.items():
    for seed in (11, 22, 33):
        p = f"chars/raw/{name}_flux{seed}.jpg"
        ok = get(f"https://image.pollinations.ai/prompt/{q(STYLE + '. ' + desc)}?width=768&height=1152&seed={seed}&nologo=true&model=flux", p)
        print(name, "flux", seed, ok, flush=True); time.sleep(4)
    if name in REF:
        for seed in (5, 6):
            p = f"chars/raw/{name}_ref{seed}.jpg"
            prompt = f"Same character, same look and clothes, standing straight FULL BODY head to toe, empty hands holding nothing, plain flat light grey background. {desc}"
            ok = get(f"https://image.pollinations.ai/prompt/{q(prompt)}?model=kontext&image={q(REF[name])}&width=768&height=1152&seed={seed}&nologo=true", p)
            print(name, "kontext", seed, ok, flush=True); time.sleep(4)

from rembg import remove, new_session
sess = new_session("isnet-anime")
for f in sorted(os.listdir("chars/raw")):
    try:
        im = Image.open(f"chars/raw/{f}").convert("RGBA")
        w, h = im.size
        im = im.crop((0, 0, w, int(h * 0.94)))  # cut watermark strip
        out = remove(im, session=sess)
        bb = out.getbbox()
        if bb: out = out.crop(bb)
        out.save(f"chars/cut/{f.rsplit('.',1)[0]}.png")
        print("cut", f, out.size)
    except Exception as e:
        print("cut fail", f, e)

# contact sheet for review
cuts = sorted(os.listdir("chars/cut"))
T = 300
sheet = Image.new("RGB", (T * 6, T * 3 + 10), (120, 170, 120))
for i, f in enumerate(cuts):
    im = Image.open(f"chars/cut/{f}").convert("RGBA"); im.thumbnail((T - 10, T - 10))
    sheet.paste(im, ((i % 6) * T + 5, (i // 6) * T + 5), im)
sheet.save("chars/sheet.jpg", quality=85)
open("chars/index.txt", "w").write("\n".join(cuts))
