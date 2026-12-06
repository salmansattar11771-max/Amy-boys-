"""Generate real-sounding SFX with an open audio model.
Stable Audio Open (needs HF_TOKEN + accepted license) if available, otherwise AudioLDM2 (open, no token)."""
import os, sys, time, traceback
import numpy as np, scipy.io.wavfile as wv
OUT = sys.argv[1] if len(sys.argv) > 1 else "out/sfxlib"; os.makedirs(OUT, exist_ok=True)
SFX = {  # name: (prompt, seconds)
 "fire": ("crackling fire in a blacksmith furnace, burning coals, steady flames, close microphone", 8),
 "sizzle": ("red hot iron rod sizzling and hissing, steam, metal cooling", 4),
 "thud": ("single heavy low thud impact on wooden floor, deep boom", 3),
 "door": ("car door slamming shut, metallic thunk, outdoors", 3),
 "step": ("one footstep on stone ground, leather shoe, clear", 2),
 "glass": ("a drinking glass falling and shattering on a tile floor, glass shards scattering", 4),
 "book": ("books falling on a hard floor, thump and papers", 3),
 "clang": ("heavy iron rod hitting a metal surface, loud metallic clang with ring", 4),
 "punch": ("a hard punch impact, body hit, short thump", 2),
 "phone": ("smartphone ringtone ringing, classic phone ring", 6),
 "drone": ("dark ominous cinematic drone, low sustained tension, suspense", 8),
}
tok = os.getenv("HF_TOKEN", "").strip()
pipe, kind = None, None
import torch
if tok:
    try:
        from diffusers import StableAudioPipeline
        pipe = StableAudioPipeline.from_pretrained("stabilityai/stable-audio-open-1.0", torch_dtype=torch.float32, token=tok); kind = "stable-audio-open"
    except Exception:
        traceback.print_exc(); pipe = None
if pipe is None:
    from diffusers import AudioLDM2Pipeline
    pipe = AudioLDM2Pipeline.from_pretrained("cvssp/audioldm2", torch_dtype=torch.float32); kind = "audioldm2"
print("SFX MODEL:", kind, flush=True)
torch.set_num_threads(os.cpu_count() or 2)
for name, (prompt, secs) in SFX.items():
    t = time.time()
    try:
        g = torch.Generator("cpu").manual_seed(11)
        if kind == "stable-audio-open":
            a = pipe(prompt, negative_prompt="low quality, music, speech", num_inference_steps=60, audio_end_in_s=float(secs), generator=g).audios[0].float().cpu().numpy()
            a = a.mean(0); sr = 44100
        else:
            a = pipe(prompt, negative_prompt="low quality, music, speech, noise", num_inference_steps=40, audio_length_in_s=float(secs), generator=g).audios[0]; sr = 16000
        a = np.asarray(a, dtype=np.float32).reshape(-1)
        if sr != 44100: a = np.interp(np.linspace(0, len(a) - 1, int(len(a) * 44100 / sr)), np.arange(len(a)), a).astype(np.float32)
        a = a / (np.abs(a).max() + 1e-9) * .9
        wv.write(f"{OUT}/{name}.wav", 44100, (a * 32767).astype(np.int16)); print(f"sfx {name} ok {time.time()-t:.0f}s", flush=True)
    except Exception:
        traceback.print_exc()
print("SFX DONE", sorted(os.listdir(OUT)), flush=True)
