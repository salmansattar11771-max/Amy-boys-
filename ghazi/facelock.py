"""Lock each character's face with FaceFusion (CPU) using the 6 reference portraits. usage: facelock.py IMGDIR OUTDIR"""
import os, shutil, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(__file__))
import story as S
src, dst = sys.argv[1], sys.argv[2]; os.makedirs(dst, exist_ok=True)
REF = {"c1": "char_01_ghazi_age12", "c2": "char_02_baba_sher_dil", "c3": "char_03_commander_ghazi", "c4": "char_04_mahnoor", "c5": "char_05_zarmeena"}
FILT = {"c1": ("male", 3, 17), "c2": ("male", 50, 100), "c3": ("male", 19, 40), "c4": ("female", 15, 45), "c5": ("female", 15, 45)}
FF = os.path.abspath("ff"); jobs, c = [], 0
for seg in S.SEGS:
    for k in range(seg[4]):
        c += 1; main = seg[6][0]
        jobs.append((c, main, "c6" in seg[6]))
ok, skipped, failed = [], [], []
def run(j):
    clip, main, has6 = j
    s, d = f"{os.path.abspath(src)}/{clip:03d}.jpg", f"{os.path.abspath(dst)}/{clip:03d}.jpg"
    if has6 or main not in REF or not os.path.exists(s):
        shutil.copy(s, d); skipped.append(clip); return
    g, a0, a1 = FILT[main]
    base = ["python", "facefusion.py", "headless-run", "--source-paths", os.path.abspath(f"refs/{REF[main]}.jpg"), "--target-path", s, "--output-path", d,
            "--processors", "face_swapper", "--face-swapper-model", "inswapper_128", "--execution-providers", "cpu", "--face-selector-mode", "one", "--face-selector-order", "large-small"]
    tries = [base + ["--face-selector-gender", g, "--face-selector-age-start", str(a0), "--face-selector-age-end", str(a1)], base]
    for t in tries:
        if os.path.exists(d): os.remove(d)
        r = subprocess.run(t, cwd=FF, capture_output=True, text=True)
        if r.returncode == 0 and os.path.exists(d) and os.path.getsize(d) > 5000:
            ok.append((clip, "filtered" if t is tries[0] else "plain")); return
        last = (r.stdout + r.stderr)[-300:]
    shutil.copy(s, d); failed.append((clip, last.replace("\n", " ")))
t0 = time.time()
with ThreadPoolExecutor(2) as ex:
    for i, _ in enumerate(ex.map(run, jobs)):
        if (i + 1) % 10 == 0: print(f"facelock {i+1}/{len(jobs)} ({time.time()-t0:.0f}s) swapped={len(ok)} failed={len(failed)}", flush=True)
print(f"FACELOCK DONE swapped={len(ok)} (filtered {sum(1 for _,m in ok if m=='filtered')}) skipped={len(skipped)} failed={len(failed)} in {time.time()-t0:.0f}s", flush=True)
for f in failed[:5]: print("fail", f, flush=True)
