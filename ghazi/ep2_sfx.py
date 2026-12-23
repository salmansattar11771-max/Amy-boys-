import numpy as np, torch, scipy.io.wavfile as wv
import torch, torch.jit, sys
print("torch", torch.__version__, torch.__file__, hasattr(torch.jit, "script"), flush=True)
try:
    import transformers.models.vits.modeling_vits
except Exception:
    import traceback; print(traceback.format_exc()[:2500], flush=True); sys.exit(1)
from diffusers import AudioLDM2Pipeline
S = {"wind": ("soft cold early morning wind, outdoor ambience", 10), "birds": ("birds chirping at dawn, calm morning", 10),
     "campus": ("outdoor university campus, distant crowd chatter and footsteps", 10), "library": ("quiet library room tone, pages turning softly", 10),
     "knock": ("three knocks on a wooden door", 3), "brakes": ("two cars braking hard, tyres screeching to a stop", 4),
     "engine": ("car engine starting and accelerating fast", 5), "cut": ("phone call disconnected, three short beeps", 3)}
p = AudioLDM2Pipeline.from_pretrained("cvssp/audioldm2", torch_dtype=torch.float32)
for n, (q, d) in S.items():
    a = p(q, negative_prompt="low quality, music, speech", num_inference_steps=40, audio_length_in_s=float(d), generator=torch.Generator().manual_seed(7)).audios[0]
    wv.write(f"in/{n}.wav", 16000, (a / (np.abs(a).max() + 1e-9) * 29000).astype(np.int16))
    print("sfx ok", n, flush=True)
