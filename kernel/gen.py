"""Kaggle GPU job: FLUX.1-schnell (4-bit) images -> LTX-Video image-to-video clips. Always writes outputs + log."""
import gc, json, os, subprocess, sys, time, traceback, urllib.request
try:
    urllib.request.urlopen("https://huggingface.co", timeout=15); print("INTERNET OK", flush=True)
except Exception as e:
    print("NO INTERNET:", repr(e), flush=True); sys.exit(3)
def sh(c): print("$", c, flush=True); subprocess.run(c, shell=True, check=False)
sh("pip install -q -U diffusers transformers accelerate bitsandbytes sentencepiece protobuf imageio imageio-ffmpeg 2>&1 | tail -2")
import torch
from PIL import Image
OUT = "/kaggle/working"; os.makedirs(f"{OUT}/images", exist_ok=True); os.makedirs(f"{OUT}/clips", exist_ok=True)
story = json.loads(STORY_JSON)
ch = story["characters"]
def prompt(sc):
    p = sc["image"]
    for k, v in ch.items(): p = p.replace("{" + k + "}", v)
    return f'{story["style"]}. {p}'
print("GPU:", torch.cuda.get_device_name(0) if torch.cuda.is_available() else "none", flush=True)
# ---------------- Stage A: images (open, no-token model: RealVisXL = photoreal SDXL)
def prompt(sc):
    p = sc["image"]
    for k, v in ch.items(): p = p.replace("{" + k + "}", v)
    return p + ", photorealistic, cinematic photo, natural light, 35mm, sharp detail"
try:
    from diffusers import StableDiffusionXLPipeline, AutoencoderKL
    vae = AutoencoderKL.from_pretrained("madebyollin/sdxl-vae-fp16-fix", torch_dtype=torch.float16)
    try:
        pipe = StableDiffusionXLPipeline.from_pretrained("SG161222/RealVisXL_V5.0", vae=vae, torch_dtype=torch.float16, use_safetensors=True, variant="fp16")
    except Exception:
        traceback.print_exc()
        pipe = StableDiffusionXLPipeline.from_pretrained("SG161222/RealVisXL_V5.0", vae=vae, torch_dtype=torch.float16, use_safetensors=True)
    pipe.enable_model_cpu_offload()
    for i, sc in enumerate(story["scenes"]):
        t = time.time()
        g = torch.Generator("cpu").manual_seed(100 + i)
        img = pipe(prompt=prompt(sc), negative_prompt="cartoon, 2d, illustration, painting, anime, deformed, extra limbs, blurry, text, watermark",
                   width=768, height=1344, num_inference_steps=28, guidance_scale=6.0, generator=g).images[0]
        img.save(f"{OUT}/images/s{i:02d}.png"); print(f"image {i} ok {time.time()-t:.0f}s", flush=True)
    del pipe, vae; gc.collect(); torch.cuda.empty_cache()
except Exception:
    traceback.print_exc()
# ---------------- Stage B: image-to-video
try:
    from diffusers import LTXImageToVideoPipeline
    from diffusers.utils import export_to_video
    vp = LTXImageToVideoPipeline.from_pretrained("Lightricks/LTX-Video", torch_dtype=torch.bfloat16)
    vp.enable_model_cpu_offload(); vp.vae.enable_tiling()
    for i, sc in enumerate(story["scenes"]):
        src = f"{OUT}/images/s{i:02d}.png"
        if not os.path.exists(src): continue
        t = time.time()
        try:
            im = Image.open(src).convert("RGB").resize((480, 832))
            neg = "worst quality, inconsistent motion, blurry, jittery, distorted, deformed face"
            fr = vp(image=im, prompt=sc["motion"] + ", realistic, natural motion", negative_prompt=neg, width=480, height=832,
                    num_frames=121, num_inference_steps=28, generator=torch.Generator("cpu").manual_seed(7 + i)).frames[0]
            export_to_video(fr, f"{OUT}/clips/s{i:02d}.mp4", fps=24); print(f"clip {i} ok {time.time()-t:.0f}s", flush=True)
        except Exception:
            traceback.print_exc(); torch.cuda.empty_cache()
except Exception:
    traceback.print_exc()
print("FILES", os.listdir(f"{OUT}/images"), os.listdir(f"{OUT}/clips"), flush=True)
