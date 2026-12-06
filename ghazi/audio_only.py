"""Audio-only build: reuse the audio sections of build.py and export every layer as separate mp3 files."""
import os, shutil
HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, "build.py"), encoding="utf-8").read()
M2 = "# ------------------------------------------------------------------ 2. images"
M5 = "# ------------------------------------------------------------------ 5. audio: voice timeline"
M6 = "# ------------------------------------------------------------------ 6. final"
head, audio = src[:src.index(M2)], src[src.index(M5):src.index(M6)]
tail = r'''
import shutil
A = f"{OUT}/audio"; os.makedirs(A, exist_ok=True)
def mp3(arr, name):
    arr = np.asarray(arr, dtype=np.float32); arr = arr / max(1.0, np.abs(arr).max() / .95) if np.abs(arr).max() > 0 else arr
    save_wav(f"{A}/{name}.wav", arr); sh(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{A}/{name}.wav", "-b:a", "192k", f"{A}/{name}.mp3"]); os.remove(f"{A}/{name}.wav")
sh(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{OUT}/mix.wav", "-b:a", "256k", f"{A}/0_FULL_MIX_voice_sfx_music.mp3"])
mp3(voice[:int(TOTAL * SR)], "1_voice_only_full")
mp3(sfx[:int(TOTAL * SR)], "2_sfx_only_full")
mp3((bgm * bgm_level)[:int(TOTAL * SR)], "3_music_only_full")
pad = np.zeros(int(.3 * SR), dtype=np.float32)
for name, fn in (("fire", lambda: fx_fire(4)), ("sizzle", fx_sizzle), ("thud", lambda: fx_thud(60, .4, 1.0)), ("door", fx_door), ("footstep", fx_step),
                 ("glass_shatter", fx_glass), ("book_drop", fx_book), ("metal_clang", fx_clang), ("punch", fx_punch), ("phone_ring", fx_phone), ("dark_drone", lambda: fx_drone(5))):
    mp3(np.concatenate([fn(), pad]), f"sfx_{name}")
for kind, label in (("A", "dark_epic"), ("B", "romantic"), ("C", "action")):
    if os.getenv("MUSIC_STEM"): break
    a = loop_to(tracks[kind], 30) if kind in tracks else synth_bgm(kind, 30)
    mp3(a, f"music_{kind}_{label}_{'musicgen' if kind in tracks else 'synth'}")
for s in SEGS:
    shutil.copy(f"{AUD}/seg_{s[0]:02d}.mp3", f"{A}/voice_seg{s[0]:02d}.mp3")
if not os.getenv("VOICE_DIR"): open(f"{A}/script_tashkeel.txt", "w", encoding="utf-8").write("\n\n".join(f"[SEG {s[0]:02d}]\n" + clean(s[8]) for s in SEGS))
print("AUDIO DONE", f"{TOTAL:.1f}s", sorted(os.listdir(A)), flush=True)
'''
exec(compile(head + audio + tail, "audio_only_combined.py", "exec"), {"__name__": "__main__", "__file__": os.path.join(HERE, "build.py")})
