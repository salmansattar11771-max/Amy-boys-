import gc, json, os, subprocess, sys, time, traceback, urllib.request
try:
    urllib.request.urlopen("https://huggingface.co", timeout=15); print("INTERNET OK", flush=True)
except Exception as e:
    print("NO INTERNET", repr(e), flush=True); sys.exit(3)
subprocess.run("pip install -q -U diffusers transformers accelerate sentencepiece protobuf 2>&1 | tail -1", shell=True)
import torch
OUT = "/kaggle/working/img"; os.makedirs(OUT, exist_ok=True)
jobs = json.loads(PROMPTS_JSON)
print("GPU:", torch.cuda.get_device_name(0), "jobs", len(jobs), flush=True)
from diffusers import StableDiffusionXLPipeline, AutoencoderKL
vae = AutoencoderKL.from_pretrained("madebyollin/sdxl-vae-fp16-fix", torch_dtype=torch.float16)
try:
    pipe = StableDiffusionXLPipeline.from_pretrained("SG161222/RealVisXL_V5.0", vae=vae, torch_dtype=torch.float16, use_safetensors=True, variant="fp16")
except Exception:
    pipe = StableDiffusionXLPipeline.from_pretrained("SG161222/RealVisXL_V5.0", vae=vae, torch_dtype=torch.float16, use_safetensors=True)
pipe.enable_model_cpu_offload()
neg = "cartoon, illustration, painting, anime, deformed, extra limbs, extra fingers, blurry, text, watermark, low quality"
for j in jobs:
    t = time.time()
    try:
        im = pipe(prompt=j["prompt"], negative_prompt=neg, width=1344, height=768, num_inference_steps=24, guidance_scale=5.5,
                  generator=torch.Generator("cpu").manual_seed(2000 + j["clip"])).images[0]
        im.save(f'{OUT}/{j["clip"]:03d}.png'); print(f'image {j["clip"]} ok {time.time()-t:.0f}s', flush=True)
    except Exception:
        traceback.print_exc(); torch.cuda.empty_cache()
print("DONE", len(os.listdir(OUT)), flush=True)
