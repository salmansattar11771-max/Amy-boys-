#!/usr/bin/env python3
"""Episode builder: SCRIPT -> out/episode_16x9.mp4 + out/episode_reel.mp4"""
import asyncio, io, math, multiprocessing as mp, os, subprocess, sys, wave
import numpy as np
import cairosvg
from PIL import Image
import toon2 as T

FPS, SR = 25, 44100
OUT = "out"; os.makedirs(OUT, exist_ok=True)
FAKE = os.getenv("FAKE_TTS") == "1"
SCALE = float(os.getenv("RSCALE", "1.0"))
LIMIT = int(os.getenv("LIMIT", "0"))  # only first N shots (testing)
OW, OH = int(1280 * SCALE), int(720 * SCALE)

# voice name -> (edge voice, pitch, rate)   [styles taken from the reference audio report]
VOICES = {
    "chotu": ("ur-PK-AsadNeural", "+6Hz", "-2%"),      # clear, confident hero
    "gudiya": ("ur-IN-GulNeural", "+6Hz", "-2%"),      # sweet, expressive girl
    "bablu": ("ur-PK-UzmaNeural", "+48Hz", "+8%"),     # smallest kid, innocent high pitch
    "moti": ("ur-IN-SalmanNeural", "-14Hz", "-8%"),    # heavy, bossy
    "tinku": ("ur-IN-SalmanNeural", "+38Hz", "+8%"),   # twins: thin, naughty
    "pinku": ("ur-PK-AsadNeural", "+42Hz", "+10%"),
    "mithu": ("ur-PK-AsadNeural", "+55Hz", "+16%"),    # chirpy monkey
    "jugnu": ("ur-IN-GulNeural", "+40Hz", "-8%"),      # soft magical fairy
    "sardar": ("ur-IN-SalmanNeural", "-34Hz", "-14%"), # deep villain
    "daku1": ("ur-PK-AsadNeural", "-18Hz", "-4%"),
    "daku2": ("ur-IN-SalmanNeural", "-6Hz", "+0%"),
}

# ----------------------------------------------------------------------------------- SCRIPT
# cast spec: name@x[:pose][~emo][!]   (! = face left)   cam: w / m / c    music: style
def S(mood, cast, who=None, text=None, cam="w", music=None, dur=0.0, walk=0, sfx=(), emo=None, tail=1.1):
    return dict(mood=mood, cast=cast, who=who, text=text, cam=cam, music=music, dur=dur, walk=walk, sfx=list(sfx), emo=emo, tail=tail)

D, P, C = "day", "deep", "camp"
SCRIPT = [
 # ---- 1. picnic plan
 S(D, "tinku@330 pinku@520 moti@900!", music="happy", dur=3.0),
 S(D, "tinku@330 pinku@520 moti@900!:hips", "moti", "اوئے ٹنکو پنکو! آج ہم سندر جنگل میں پکنک منانے جائیں گے، سمجھے؟", "m", emo="happy"),
 S(D, "tinku@330:cheer~happy pinku@520:cheer~happy moti@900!", ["tinku", "pinku"], "واہ واہ! پکنک! پکنک! موتی بھائی زندہ باد!", "w", sfx=[("pop", .4)]),
 S(D, "tinku@330 pinku@520 moti@900!:hips", "moti", "اور کھانا؟ کھانا میں اپنا الگ لوں گا، تم دونوں بس لڈو اٹھانا۔", "c", emo="happy"),
 S(D, "tinku@330~sad pinku@520 moti@900!", "tinku", "لیکن موتی بھائی، لڈو تو ہم بھی کھائیں گے!", "m"),
 S(D, "tinku@330 pinku@520:point~angry moti@900!", "pinku", "ہاں ہاں! آدھے آدھے!", "m"),
 S(D, "tinku@330 pinku@520 moti@900!:hips", "moti", "ہاہا! ٹھیک ہے، چلو چلو، باقی دوستوں کو بھی بلاتے ہیں۔", "m", emo="happy"),
 S(D, "chotu@260:walk gudiya@470:walk bablu@650:walk mithu@840:walk", music="travel", walk=1, dur=5.0),
 S(D, "chotu@330 gudiya@600 bablu@800 mithu@1000", "gudiya", "چھوٹو بھیا، آج موسم کتنا پیارا ہے! ایسا لگتا ہے جیسے جنگل ہمیں بلا رہا ہے۔", "m", emo="happy"),
 S(D, "chotu@330 gudiya@600 bablu@800 mithu@1000", "chotu", "ہاں گڑیا! اور آج کا دن پکنک کے لیے بالکل ٹھیک ہے۔", "m", emo="happy"),
 S(D, "chotu@330 gudiya@600 bablu@800:cheer mithu@1000", "bablu", "چھوٹو بھیا، میں بھی چلوں گا! میں تو سب سے آگے چلوں گا!", "c", emo="happy"),
 S(D, "chotu@330 gudiya@600 bablu@800 mithu@1000:cheer", "mithu", "کھی کھی کھی! بابلو سب سے آگے، اور میں سب سے اوپر درختوں پر!", "c", emo="happy", sfx=[("boing", .3)]),
 S(D, "moti@360:wave tinku@600:wave pinku@800:wave chotu@1050!", "moti", "ارے رکو رکو! ہم بھی تمہارے ساتھ چل رہے ہیں!", "w"),
 S(D, "moti@360 tinku@600 pinku@800 chotu@1050!:wave", "chotu", "آ جاؤ موتی! جتنے زیادہ دوست، اتنی زیادہ مزے دار پکنک!", "m", emo="happy"),
 S(D, "moti@360:point tinku@600 pinku@800 chotu@1050!", "moti", "تو پھر دیر کس بات کی؟ سندر جنگل کی طرف چلو!", "m", emo="happy"),
 S(D, "chotu@200:walk gudiya@380:walk bablu@520:walk mithu@660:walk moti@860:walk tinku@1040:walk pinku@1180:walk", music="travel", walk=1, dur=6.0),
 # ---- 2. jungle entry + maze
 S(D, "tinku@420:walk pinku@640:walk moti@900:walk chotu@180:walk", ["tinku", "pinku"], "لا لا لا لا، جنگل کی سیر، لا لا لا لا، نہ کوئی غیر!", "w", walk=1, emo="happy"),
 S(D, "moti@640:walk", None, None, "m", walk=1, dur=2.0, sfx=[("boing", 1.2), ("thud", 1.3)]),
 S(D, "moti@800~sad tinku@400:cheer~happy pinku@560:cheer~happy", ["tinku", "pinku"], "ہاہاہا! موتی بھائی گر گئے!", "w", sfx=[("pop", .3)]),
 S(D, "moti@700:fist~angry tinku@360 pinku@1000", "moti", "چپ! کس نے کہا میں گرا ہوں؟ میں تو زمین کو سلام کر رہا تھا!", "c", emo="angry"),
 S(D, "chotu@640:hips gudiya@880 moti@330!", "chotu", "چلو چلو، اب آگے بڑھتے ہیں۔ جنگل میں دیر نہیں کرنی چاہیے۔", "m"),
 S(P, "chotu@200:walk gudiya@380:walk bablu@520:walk mithu@660:walk moti@860:walk tinku@1040:walk pinku@1180:walk", music="suspense", walk=1, dur=5.0),
 S(P, "gudiya@640:scared~scared chotu@330 bablu@900", "gudiya", "چھوٹو بھیا، یہ درخت تو سب ایک جیسے لگ رہے ہیں۔ کیا ہم راستہ بھول گئے ہیں؟", "c", emo="scared"),
 S(P, "tinku@400:scared pinku@620:scared moti@900", "tinku", "ہاں ہاں! یہ تو بھول بھلیاں ہے!", "m", emo="scared"),
 S(P, "moti@640:scared tinku@330 pinku@980", "moti", "مم... میں تو کہتا ہوں واپس چلتے ہیں! مجھے بھوک بھی لگ رہی ہے۔", "c", emo="scared"),
 S(P, "chotu@640:hips gudiya@330 bablu@930 mithu@1100", "chotu", "گھبراؤ نہیں! دوست ساتھ ہوں تو کوئی مشکل نہیں۔ ذرا آرام کرتے ہیں، پھر سوچتے ہیں۔", "c", emo="happy"),
 S(P, "mithu@640:cheer chotu@330 gudiya@900", "mithu", "کھی کھی! میں درخت پر چڑھ کر دیکھتا ہوں!", "c", emo="happy", sfx=[("boing", .2)]),
 S(P, "mithu@640:point chotu@330 gudiya@900", "mithu", "ارے! آگے صاف جگہ ہے، پکنک کے لیے بالکل ٹھیک!", "c", emo="happy"),
 S(P, "chotu@640:point gudiya@330 bablu@900 mithu@1100", "chotu", "شاباش مِٹھو! چلو سب وہاں چلتے ہیں۔", "m", emo="happy"),
 # ---- 3. picnic + fairy
 S(D, "chotu@300 gudiya@480 bablu@650 mithu@820 moti@980! tinku@1100! pinku@1210!", music="happy", dur=4.0),
 S(D, "gudiya@640:wave chotu@330 bablu@900", "gudiya", "لو بھئی، میں نے امی سے لڈو اور پکوڑے بنوا کر رکھے ہیں۔", "m", emo="happy"),
 S(D, "moti@640:cheer tinku@330 pinku@980", "moti", "لڈو! لڈو کہاں ہیں؟ مجھے دو، مجھے دو!", "c", emo="happy"),
 S(D, "tinku@500:cheer~happy pinku@800:cheer~happy moti@1050!", ["tinku", "pinku"], "ہم پہلے! ہم پہلے!", "w", sfx=[("boing", .4), ("pop", .9)], tail=1.6),
 S(D, "chotu@640:hips gudiya@330 moti@1000!", "chotu", "ارے ارے، لڑو نہیں! سب کو برابر ملے گا۔", "m", emo="happy"),
 S(D, "bablu@500:point gudiya@800 jugnu@1100", "bablu", "گڑیا باجی، دیکھو! کتنی پیاری روشنی والی پری!", "m", music="magic", emo="happy", sfx=[("sparkle", .2)]),
 S(D, "gudiya@640:cheer bablu@330", "gudiya", "واہ! کتنے رنگ برنگے پھول! بابلو، چلو پھول دیکھتے ہیں۔", "c", emo="happy"),
 S(D, "jugnu@900 bablu@400:wave", "jugnu", "ہی ہی... آؤ، میرے پیچھے آؤ ننھے دوست...", "m", sfx=[("sparkle", .3)]),
 S(D, "chotu@640:hips bablu@330 gudiya@930", "chotu", "بابلو، دور مت جانا، یہیں رہنا۔", "m"),
 S(D, "bablu@640:cheer~happy", "bablu", "ٹھیک ہے بھیا!", "c", emo="happy"),
 # ---- 4. bablu lost
 S(P, "bablu@300:walk", music="suspense", walk=1, dur=5.0, sfx=[("sparkle", 1.0)]),
 S(P, "bablu@640:scared~scared", "bablu", "پری، پری، کہاں چلی گئی؟ ارے! میں تو بہت دور آ گیا ہوں... چھوٹو بھیا؟", "c", emo="scared"),
 S(P, "bablu@640:scared~sad", "bablu", "مجھے ڈر لگ رہا ہے! کوئی ہے؟ بچاؤ!", "c", emo="scared"),
 S(D, "gudiya@640:scared chotu@330 moti@930", "gudiya", "ارے! بابلو کہاں ہے؟ وہ تو یہیں تھا!", "m", emo="scared"),
 S(D, "chotu@640:scared gudiya@330", "chotu", "بابلو! بابلو! کہاں ہو؟", "c", emo="scared"),
 S(D, "moti@640:scared chotu@330 gudiya@930", "moti", "مجھے لگتا ہے وہ جنگل میں گھس گیا ہے!", "m", emo="scared"),
 S(D, "chotu@640:fist gudiya@330 mithu@930", "chotu", "ہمیں فوراً اسے ڈھونڈنا ہے! گڑیا، تم چاک سے درختوں پر کراس کا نشان لگاتی جاؤ تاکہ ہم واپسی کا راستہ نہ بھولیں۔", "m", music="suspense", emo="angry"),
 S(D, "gudiya@640:fist chotu@330", "gudiya", "ٹھیک ہے چھوٹو بھیا، ہم پوری کوشش کریں گے۔", "c", emo="happy"),
 # ---- 5. bandits
 S(C, "sardar@500:fist daku1@800 daku2@1050!", music=None, dur=4.0, sfx=[("chop", .4), ("chop", 1.2), ("chop", 2.0), ("chop", 2.8)]),
 S(C, "daku1@640:hips sardar@330 daku2@980", "daku1", "سردار، آج تو لکڑیاں کاٹ کاٹ کر میرے ہاتھ تھک گئے!", "m", emo="sad"),
 S(C, "sardar@640:fist daku1@330 daku2@980", "sardar", "ہاہاہا! تھکنا نہیں، بیوقوف! یہ لکڑیاں شہر میں بیچ کر ہم امیر ہو جائیں گے!", "c", emo="happy"),
 S(C, "daku2@640:hips sardar@330 daku1@980", "daku2", "سردار، سنا ہے جنگل میں کچھ بچے بھی گھوم رہے ہیں۔", "m"),
 S(C, "sardar@640:hips~angry daku1@330 daku2@980", "sardar", "بچے؟ ہاہاہاہا! اگر کوئی بچہ ہاتھ لگا تو اس سے کام کروائیں گے!", "c", emo="angry", music="suspense"),
 S(C, "bablu@640:scared~sad", "bablu", "میں کہاں ہوں؟ مجھے گھر جانا ہے...", "c", emo="sad"),
 S(C, "daku1@640:point sardar@330 daku2@980", "daku1", "سردار! وہ دیکھو، ایک چھوٹا سا بچہ!", "m", emo="happy"),
 S(C, "sardar@640:point~angry daku1@330 daku2@980", "sardar", "پکڑو اسے! بھاگنے نہ پائے!", "c", emo="angry", music="action"),
 S(C, "bablu@250:walk daku1@560:walk daku2@760:walk sardar@980:walk", music="action", walk=1, dur=6.0, sfx=[("boing", 3.0)]),
 S(C, "bablu@640:scared", "bablu", "بچاؤ! چھوٹو بھیا بچاؤ!", "c", emo="scared"),
 S(C, "sardar@800:fist bablu@420:scared~scared", "sardar", "ہاہاہا! پکڑ لیا! اب تم ہمارا کام کرو گے، سمجھے؟", "m", emo="happy"),
 S(C, "bablu@500:fist~angry sardar@900!", "bablu", "چھوڑو مجھے! میرے بھیا آ کر تمہیں مزہ چکھائیں گے!", "m", emo="angry"),
 # ---- 6. friends give up + fairy
 S(P, "moti@640:scared~sad tinku@330 pinku@980", "moti", "ہائے میں تو تھک گیا! سانس ہی نہیں آ رہی!", "m", music="suspense", emo="sad"),
 S(P, "tinku@640:hips~sad moti@330 pinku@980", "tinku", "ہم بھی تھک گئے موتی بھائی۔ ہم تو واپس جا رہے ہیں!", "m", emo="sad"),
 S(P, "moti@640:hips tinku@330 pinku@980", "moti", "ہاں ہاں، میں بھی چلتا ہوں۔ بابلو خود آ جائے گا!", "m"),
 S(P, "chotu@640:fist~angry moti@330 tinku@900", "chotu", "تم لوگ ایسے کیسے جا سکتے ہو؟ ٹھیک ہے، میں اور گڑیا خود ڈھونڈ لیں گے۔", "c", emo="angry"),
 S(P, "moti@300:walk tinku@520:walk pinku@720:walk chotu@1000!:fist gudiya@1150!", music="suspense", walk=1, dur=4.0),
 S(P, "chotu@640:scared~sad gudiya@330", "chotu", "بابلو، تم کہاں ہو؟ میں تمہیں چھوڑ کر کبھی نہیں جاؤں گا۔", "c", emo="sad"),
 S(P, "jugnu@800 chotu@400 gudiya@220", "jugnu", "فکر نہ کرو چھوٹو، میں جانتی ہوں بابلو کہاں ہے۔", "m", music="magic", sfx=[("sparkle", .2)]),
 S(P, "gudiya@640:wave chotu@330", "gudiya", "تم کون ہو؟ تم تو بہت خوبصورت ہو!", "c", emo="happy"),
 S(P, "jugnu@800 chotu@400 gudiya@220", "jugnu", "میں جگنو پری ہوں، اس جنگل کی رکھوالی۔ بابلو کو ڈاکوؤں نے پکڑ لیا ہے۔ میرے پیچھے آؤ!", "m"),
 S(P, "chotu@640:fist~angry gudiya@330 mithu@930", "chotu", "چلو گڑیا! بابلو کو بچانا ہے!", "m", emo="angry"),
 S(P, "mithu@640:cheer chotu@330 gudiya@930", "mithu", "میں بھی آ رہا ہوں! کھی کھی!", "c", emo="happy"),
 S(P, "chotu@250:walk gudiya@420:walk mithu@600:walk jugnu@900", music="action", walk=1, dur=5.0),
 # ---- 7. fight
 S(C, "sardar@900!:fist daku1@600 daku2@300 bablu@1100:scared~sad", "sardar", "اب لکڑیاں کٹواؤ، ننھے مہمان!", "m", music="suspense", emo="happy"),
 S(C, "chotu@330:fist~angry sardar@930!", "chotu", "رک جاؤ! بابلو کو فوراً چھوڑ دو!", "m", music="action", emo="angry"),
 S(C, "sardar@930!:point~angry daku1@750! daku2@580! chotu@300:fist", "sardar", "ہاہاہا! ایک بچہ ہمیں روکے گا؟ پکڑو اسے!", "w", emo="angry"),
 S(C, "chotu@500:fist~angry daku1@750!:fist~angry", music="action", dur=3.0, sfx=[("punch", .5), ("punch", 1.2), ("punch", 2.0)]),
 S(C, "daku1@640:scared~sad", "daku1", "آہ! میری ناک!", "c", emo="sad", sfx=[("punch", .1)]),
 S(C, "mithu@400:cheer~happy daku2@800!:scared", "mithu", "یہ لو مٹکے کی سوغات! کھی کھی!", "w", emo="happy", sfx=[("pot", 1.4)]),
 S(C, "daku2@640:scared~sad", "daku2", "ارے میرا سر! یہ کیا ہو گیا؟", "c", emo="sad"),
 S(C, "gudiya@600:point bablu@900:scared", "gudiya", "بابلو، جلدی کرو، رسی کھل گئی!", "m", emo="happy"),
 S(C, "bablu@640:cheer~happy", "bablu", "شکریہ گڑیا باجی!", "c", emo="happy"),
 S(C, "sardar@800!:fist~angry chotu@350:fist~angry", "sardar", "تم سب کو میں چھوڑوں گا نہیں!", "w", emo="angry", sfx=[("whoosh", 1.5)]),
 S(C, "jugnu@400 chotu@800:point", "jugnu", "چھوٹو، اوپر دیکھو! وہ لکڑیوں کا ڈھیر!", "m", sfx=[("sparkle", .2)]),
 S(C, "chotu@640:fist~angry", "chotu", "شاباش جگنو! یہ لو سردار!", "c", emo="angry", sfx=[("punch", 2.0), ("crash", 2.3)]),
 S(C, "sardar@500:scared~sad daku1@750:scared~sad daku2@980:scared~sad", music="action", dur=3.5, sfx=[("crash", .3), ("thud", 1.0), ("thud", 1.6)]),
 S(C, "sardar@640:scared~sad", "sardar", "ہائے... ہم ہار گئے...", "c", emo="sad"),
 S(C, "chotu@640:point~angry daku1@300!:scared daku2@980:scared", "chotu", "اب لکڑیاں خود اٹھاؤ، اور آئندہ بچوں کو تنگ نہ کرنا!", "m", emo="angry"),
 # ---- 8. ending
 S(D, "chotu@250 gudiya@420 bablu@580 mithu@740 jugnu@900 moti@1040! tinku@1140! pinku@1220!", music="ending", dur=4.0),
 S(D, "moti@640:scared~sad chotu@330", "moti", "ہم... ہم معافی چاہتے ہیں۔ ہم تو ڈر کر بھاگ گئے تھے۔", "c", emo="sad"),
 S(D, "chotu@640:hips gudiya@330", "chotu", "کوئی بات نہیں موتی۔ غلطی ہر کسی سے ہوتی ہے، مگر دوست کو کبھی اکیلا نہیں چھوڑتے۔", "c", emo="happy"),
 S(D, "moti@640:cheer~happy", "moti", "ٹھیک ہے چھوٹو، آئندہ ہم کبھی ایسا نہیں کریں گے۔", "c", emo="happy"),
 S(D, "bablu@640:cheer~happy", "bablu", "شکریہ چھوٹو بھیا! اور شکریہ جگنو پری!", "c", emo="happy"),
 S(D, "jugnu@640", "jugnu", "دوستی اور ہمت سے ہر مشکل آسان ہو جاتی ہے۔ اللہ حافظ!", "c", sfx=[("sparkle", .2), ("sparkle", 2.5)]),
 S(D, "chotu@260:cheer~happy gudiya@420:cheer~happy bablu@580:cheer~happy mithu@740:cheer~happy moti@920!:cheer~happy tinku@1060!:cheer~happy pinku@1190!:cheer~happy", ["tinku", "pinku"], "ہاہاہا! پکنک زندہ باد!", "w", sfx=[("pop", .3), ("boing", .8)], tail=2.5),
]
if LIMIT:
    SCRIPT = SCRIPT[:LIMIT]

# ----------------------------------------------------------------------------------- helpers
def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        print(r.stderr[-1500:]); raise SystemExit("failed: " + cmd[0])
    return r.stdout


def parse_cast(spec):
    out = []
    for tok in spec.split():
        flip = -1 if "!" in tok else 1
        tok = tok.replace("!", "")
        emo = "neutral"; pose = "idle"
        if "~" in tok: tok, emo = tok.split("~")
        if ":" in tok: tok, pose = tok.split(":")
        name, x = tok.split("@")
        out.append(dict(name=name, x=float(x), pose=pose, emo=emo, flip=flip))
    return out


def load_wav(path):
    sh(["ffmpeg", "-y", "-loglevel", "error", "-i", path, "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le", path + ".wav"])
    with wave.open(path + ".wav") as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768


def write_wav(path, x):
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


async def tts_one(text, who, path, sem):
    import edge_tts
    voice, pitch, rate = VOICES[who]
    async with sem:
        for k in range(5):
            try:
                v = voice if k < 3 else "ur-PK-AsadNeural"
                await edge_tts.Communicate(text, v, rate=rate, pitch=pitch).save(path)
                if os.path.getsize(path) > 1500:
                    return
            except Exception as e:
                print("tts retry", who, e); await asyncio.sleep(2 + k)
    raise SystemExit("tts failed: " + text[:30])


def synth_voices():
    jobs = []
    for i, s in enumerate(SCRIPT):
        if s["text"]:
            whos = s["who"] if isinstance(s["who"], list) else [s["who"]]
            for w in whos:
                jobs.append((i, w, s["text"], f"{OUT}/v{i:03d}_{w}.mp3"))
    if FAKE:
        res = {}
        for i, w, t, p in jobs:
            n = int(SR * (1.2 + 0.07 * len(t))); tt = np.arange(n) / SR
            res[(i, w)] = (np.sin(2 * math.pi * 150 * tt) * (np.sin(tt * 9) ** 2) * 0.6).astype(np.float32)
        return res
    async def run():
        sem = asyncio.Semaphore(4)
        await asyncio.gather(*[tts_one(t, w, p, sem) for i, w, t, p in jobs])
    asyncio.run(run())
    return {(i, w): load_wav(p) for i, w, t, p in jobs}


# ----------------------------------------------------------------------------------- timeline
VOICE = synth_voices()
LEAD = 0.35
shots = []; t0 = 0.0
for i, s in enumerate(SCRIPT):
    parts = [(k, v) for k, v in VOICE.items() if k[0] == i]
    dl = max([len(v) / SR for _, v in parts], default=0.0)
    ln = max(s["dur"], (LEAD + dl + s["tail"]) if dl else s["dur"], 1.6)
    shots.append(dict(i=i, start=t0, len=ln, voice_at=t0 + LEAD))
    t0 += ln
TOTAL = t0; NF = int(TOTAL * FPS)
print(f"{len(SCRIPT)} shots, total {TOTAL:.1f}s ({TOTAL/60:.1f} min), {NF} frames", flush=True)

voice_track = np.zeros(int(TOTAL * SR) + SR, dtype=np.float32)
speaker_env = np.zeros(NF, dtype=np.float32)
hop = SR // FPS
for (i, w), v in VOICE.items():
    a = int(shots[i]["voice_at"] * SR); voice_track[a:a + len(v)] += v
    fs = int(shots[i]["voice_at"] * FPS)
    nfr = len(v) // hop
    for k in range(nfr):
        if fs + k < NF:
            speaker_env[fs + k] = max(speaker_env[fs + k], float(np.sqrt(np.mean(v[k * hop:(k + 1) * hop] ** 2) + 1e-12)))
ref = np.percentile(speaker_env[speaker_env > 1e-3], 90) if (speaker_env > 1e-3).any() else 1.0
lv = np.convolve(np.clip(speaker_env / ref, 0, 1.5), [0.25, 0.5, 0.25], mode="same")


def mouth_of(f):
    v = lv[f]
    if v < 0.10: return 0
    if v < 0.32: return 1
    if v < 0.62: return 2 if (f // 3) % 2 else 3
    return 3


shot_of = np.zeros(NF, dtype=np.int32)
for s in shots:
    a, b = int(s["start"] * FPS), min(NF, int((s["start"] + s["len"]) * FPS))
    shot_of[a:b] = s["i"]
CAST_P = [parse_cast(s["cast"]) for s in SCRIPT]

# ----------------------------------------------------------------------------------- audio
def pluck(f, dur, amp, decay=7, bright=0.4):
    k = np.arange(int(dur * SR)) / SR
    return ((np.sin(2 * np.pi * f * k) + bright * np.sin(4 * np.pi * f * k) + bright * 0.4 * np.sin(6 * np.pi * f * k)) * np.exp(-k * decay) * amp).astype(np.float32)


def add(out, a, w):
    if a < 0 or a >= len(out): return
    n = min(len(w), len(out) - a); out[a:a + n] += w[:n]


STYLES = {  # bpm, scale, base, decay, density, minor
    "happy": (118, [0, 2, 4, 7, 9, 12, 14, 16], 261.63, 7, .55, 0),
    "travel": (134, [0, 2, 4, 7, 9, 12, 14, 16], 293.66, 8, .7, 0),
    "suspense": (70, [0, 1, 3, 6, 7, 10], 130.81, 3, .25, 1),
    "magic": (84, [0, 4, 7, 11, 12, 16, 19, 23], 523.25, 2.5, .6, 0),
    "action": (152, [0, 3, 5, 6, 7, 10, 12], 164.81, 9, .8, 1),
    "ending": (92, [0, 2, 4, 7, 9, 12], 261.63, 4, .45, 0),
}


def music_seg(style, dur, seed=0):
    bpm, sc, base, dec, dens, minor = STYLES[style]
    n = int(dur * SR); out = np.zeros(n + SR, dtype=np.float32); rnd = np.random.RandomState(seed)
    step = 60 / bpm / 2
    for i in range(int(dur / step) + 1):
        a = int(i * step * SR)
        if style == "suspense":
            if i % 8 == 0: add(out, a, pluck(base / 2, 2.0, .35, 1.2, .2))
            if i % 4 == 2 and rnd.rand() < dens: add(out, a, pluck(base * 2 ** (sc[rnd.randint(len(sc))] / 12), 1.2, .14, 3, .3))
            if i % 4 == 0: add(out, a, pluck(55, .35, .5, 12, 0))
            continue
        if rnd.rand() < dens or i % 8 == 0:
            f = base * 2 ** (sc[rnd.randint(len(sc))] / 12); add(out, a, pluck(f, .55, .20, dec))
        if i % 2 == 0:
            root = [0, 7, 9, 5] if not minor else [0, 3, 5, 7]
            add(out, a, pluck(base / 2 * 2 ** (root[(i // 8) % 4] / 12), .45, .30, 8, .1))
        if style in ("action", "travel") and i % 2 == 1:
            k = int(.05 * SR); add(out, a, (rnd.randn(k) * np.exp(-np.arange(k) / (SR * .01)) * .08).astype(np.float32))
        if style == "action" and i % 4 == 0:
            add(out, a, pluck(60, .25, .6, 14, 0))
        if style == "magic" and i % 2 == 0:
            add(out, a, pluck(base * 2 * 2 ** (sc[(i // 2) % len(sc)] / 12), .8, .10, 2.5, .2))
    fade = int(.5 * SR); out = out[:n]
    out[:fade] *= np.linspace(0, 1, fade); out[-fade:] *= np.linspace(1, 0, fade)
    return out


def whoosh(d=.35):
    k = int(d * SR); x = np.random.RandomState(1).randn(k); y = np.zeros(k); lp = 0.0
    for i in range(k):
        lp += (0.02 + 0.5 * math.sin(math.pi * i / k)) * (x[i] - lp); y[i] = lp
    return (y / (np.abs(y).max() + 1e-9) * np.sin(np.pi * np.arange(k) / k) * .8).astype(np.float32)


def thump(f=85, d=.12, a=.8):
    k = int(d * SR); t = np.arange(k) / SR
    return (np.sin(2 * np.pi * f * t * (1 - 3 * t)) * np.exp(-t * 28) * a).astype(np.float32)


def noise(d, decay, a=.7):
    k = int(d * SR); return (np.random.RandomState(7).randn(k) * np.exp(-np.arange(k) / (SR * decay)) * a).astype(np.float32)


def boing():
    d = .45; t = np.arange(int(d * SR)) / SR
    return (np.sin(2 * np.pi * (300 + 500 * np.sin(t * 22) * np.exp(-t * 5)) * t) * np.exp(-t * 6) * .6).astype(np.float32)


def mx(*arrs):
    n = max(len(a) for a in arrs); out = np.zeros(n, dtype=np.float32)
    for a in arrs: out[:len(a)] += a
    return out


SFX = {
    "whoosh": whoosh, "boing": boing, "thud": lambda: thump(60, .25, 1.0),
    "punch": lambda: mx(thump(120, .1, .9), noise(.1, .03, .5)), "pot": lambda: mx(noise(.5, .12, .8), thump(300, .2, .4)),
    "crash": lambda: mx(noise(1.1, .3, .9), thump(55, .6, 1.0)), "chop": lambda: mx(pluck(900, .12, .7, 40, 0.8), thump(200, .08, .6)),
    "pop": lambda: pluck(700, .15, .6, 30, .5),
    "sparkle": lambda: mx(*[pluck(1200 * 2 ** (k / 6), .5, .25, 6, .3) for k in range(5)]),
}
sfx_track = np.zeros_like(voice_track)
for s, sp in zip(shots, SCRIPT):
    if s["i"] > 0 and SCRIPT[s["i"] - 1]["mood"] != sp["mood"] or (s["i"] > 0 and s["i"] % 3 == 0):
        add(sfx_track, int((s["start"] - .08) * SR), whoosh() * .5)
    if sp["walk"]:
        k = 0
        while k * .5 < s["len"] - .3:
            add(sfx_track, int((s["start"] + .1 + k * .5) * SR), thump() * .45); k += 1
    for name, off in sp["sfx"]:
        add(sfx_track, int((s["start"] + off) * SR), SFX[name]())
music_track = np.zeros_like(voice_track)
cur, seg_start = None, 0.0
runs = []
for s, sp in zip(shots, SCRIPT):
    if sp["music"] or cur is None:
        if sp["music"] != cur:
            if cur is not None or runs: pass
            runs.append([s["start"], sp["music"]]); cur = sp["music"]
runs.append([TOTAL, None])
for (a, st), (b, _) in zip(runs[:-1], runs[1:]):
    if st:
        add(music_track, int(a * SR), music_seg(st, b - a + .3, seed=int(a)))
duck = np.convolve((np.abs(voice_track) > .02).astype(np.float32), np.ones(int(.3 * SR)) / int(.3 * SR), mode="same")
music_track *= (1 - 0.65 * np.clip(duck * 3, 0, 1))
mix = voice_track * .95 + music_track * .5 + sfx_track * .4
mix = mix / max(1.0, np.abs(mix).max() / .92)
write_wav(f"{OUT}/mix_raw.wav", mix)
sh(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{OUT}/mix_raw.wav", "-af", "loudnorm=I=-16:TP=-1.5:LRA=9", "-ar", "44100", f"{OUT}/mix.wav"])

# ----------------------------------------------------------------------------------- layers
def layer(svg):
    return Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode()))).convert("RGBA")


LAYERS = {m: (layer(T.far_layer(m)), layer(T.near_layer(m))) for m in ("day", "deep", "camp")}
print("layers ready", flush=True)


def crop_zoom(img, off, s, cx, cy):
    w, h = 1280 / s, 720 / s
    x0 = off + cx - w / 2; y0 = cy - h / 2
    return img.crop((int(x0), int(y0), int(x0 + w), int(y0 + h))).resize((OW, OH), Image.BILINEAR)


def head_y(name):
    p = T.CAST[name]; sc = p["sc"]
    return 650 - 372 * sc * (0.92 if p.get("body") in ("kid", "kid2") else 1.0)


def render(f):
    sid = int(shot_of[f]); sp = SCRIPT[sid]; sh_ = shots[sid]
    t = f / FPS; local = t - sh_["start"]; frac = min(1.0, local / sh_["len"])
    cast = CAST_P[sid]
    who = sp["who"] if isinstance(sp["who"], list) else ([sp["who"]] if sp["who"] else [])
    talking = (sh_["voice_at"] - 0.05 <= t <= sh_["voice_at"] + 12) and who
    ms = mouth_of(f) if talking else 0
    # camera
    sx = next((c["x"] for c in cast if c["name"] in who), 640)
    spk = next((c["name"] for c in cast if c["name"] in who), None)
    if sp["cam"] == "w": s0, cx, cy = 1.0, 640, 360
    elif sp["cam"] == "m": s0, cx, cy = 1.5, sx, head_y(spk) + 95 if spk else 380
    else: s0, cx, cy = 2.1, sx, head_y(spk) + 35 if spk else 330
    s = s0 * (1 + 0.05 * frac)
    cx = min(max(cx, 640 / s), 1280 - 640 / s); cy = min(max(cy, 360 / s), 720 - 360 / s)
    # background
    far, near = LAYERS[sp["mood"]]
    pan = ((sid * 377) % 1400) + (140 * local if sp["walk"] else 0)
    pan = pan % 2000
    bg = crop_zoom(far, 300 + pan * .35, s, cx, cy)
    bg.alpha_composite(crop_zoom(near, 300 + pan, s, cx, cy))
    # characters
    items = []
    for idx, c in enumerate(cast):
        isspk = c["name"] in who
        pose = "walk" if sp["walk"] else c["pose"]
        emo = (sp["emo"] if (isspk and sp["emo"]) else c["emo"])
        if emo == "neutral" and isspk and sp["emo"]: emo = sp["emo"]
        blink = ((f + idx * 17) % 82) in (0, 1, 2)
        bob = math.sin(t * 2 + idx) * 1.5
        tilt = 0.0
        shape = 0
        if isspk and talking:
            shape = ms; tilt = math.sin(t * 6) * 1.6; bob += 3 if ms >= 2 else 0
        if sp["walk"]: bob += abs(math.sin(t * 7 + idx)) * 5
        look = (0.3 * c["flip"], 0.0)
        items.append(T.human(c["name"], c["x"], 650, c["flip"], shape, blink, bob, t * 7 + idx * .8, pose, emo, look, tilt))
        if c["name"] == "jugnu":
            items.append(T.sparkle(c["x"], 440, t))
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{OW}" height="{OH}" viewBox="0 0 1280 720">'
           f'<g transform="translate(640 360) scale({s}) translate({-cx} {-cy})">{"".join(items)}</g></svg>')
    ch = Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode(), output_width=OW, output_height=OH))).convert("RGBA")
    bg.alpha_composite(ch)
    buf = io.BytesIO(); bg.convert("RGB").save(buf, "JPEG", quality=90)
    return buf.getvalue()


if __name__ == "__main__":
    enc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS), "-i", "-",
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", f"{OUT}/video_only.mp4"], stdin=subprocess.PIPE)
    n = os.cpu_count() or 2
    print("workers", n, flush=True)
    samples = {int(shots[k]["start"] * FPS) + 20 for k in range(0, len(shots), max(1, len(shots) // 6))}
    with mp.Pool(n) as pool:
        for f, jpg in enumerate(pool.imap(render, range(NF), chunksize=8)):
            enc.stdin.write(jpg)
            if f in samples: open(f"{OUT}/frame{f}.jpg", "wb").write(jpg)
            if f % 500 == 0: print(f"frame {f}/{NF}", flush=True)
    enc.stdin.close(); enc.wait()
    sh(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{OUT}/video_only.mp4", "-i", f"{OUT}/mix.wav", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", f"{OUT}/episode_16x9.mp4"])
    sh(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{OUT}/episode_16x9.mp4", "-vf", "scale=1080:608,pad=1080:1920:0:656:color=0x0b1a24",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "copy", f"{OUT}/episode_reel.mp4"])
    print("DONE", f"{TOTAL:.1f}s")
