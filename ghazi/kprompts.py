import json, sys
sys.path.insert(0, "ghazi")
import story as S
SHORT = {"c1": "12 year old Pakistani boy, short black hair, white kurta", "c2": "elderly Pakistani grandfather, long white beard, brown shawl, turban",
         "c3": "handsome muscular 22 year old Pakistani man, fair skin, black shirt", "c4": "stylish beautiful Pakistani girl, long wavy brown hair, elegant dress",
         "c5": "graceful Pakistani girl, long black hair, white dupatta, blue dress", "c6": "rough Pakistani gangsters in dark clothes holding iron rods"}
out, c = [], 0
for seg in S.SEGS:
    for k in range(seg[4]):
        c += 1
        scene = " ".join(seg[7].split()[:24])
        chars = ", ".join(SHORT[x] for x in seg[6][:2])
        out.append({"clip": c, "prompt": f"{S.SHOTS[k % len(S.SHOTS)]}, {scene}, {chars}, cinematic photo, dramatic lighting, sharp detail"})
json.dump(out, open("ghazi/prompts.json", "w"), ensure_ascii=False, indent=0)
print(len(out), max(len(o["prompt"].split()) for o in out), "max words")
