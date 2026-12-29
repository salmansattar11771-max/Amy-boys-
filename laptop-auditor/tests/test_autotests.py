# -*- coding: utf-8 -*-
import array
import math
import os
import random
import shutil
import struct

import pytest

import audit
import autotests
import make_mocks
import vision

HAS_TESS = shutil.which("tesseract") is not None


# ------------------------------------------------------------- audio loopback
def synth(left=True, right=True, noise=300, seconds=7.0, seed=1):
    """A fake microphone recording: room noise + the tones the speakers played."""
    rnd = random.Random(seed)
    n = int(autotests.RATE * seconds)
    s = array.array("h", [0] * n)
    for i in range(n):
        v = rnd.gauss(0, noise)
        t = i / autotests.RATE
        if left and 1.5 <= t < 2.7:
            v += 6000 * math.sin(2 * math.pi * autotests.LEFT_HZ * t)
        if right and 3.2 <= t < 4.4:
            v += 6000 * math.sin(2 * math.pi * autotests.RIGHT_HZ * t)
        s[i] = max(-32768, min(32767, int(v)))
    return list(s)


def test_goertzel_finds_the_right_frequency():
    tone = [int(8000 * math.sin(2 * math.pi * 1000 * i / 16000)) for i in range(1600)]
    assert autotests.goertzel_power(tone, 1000) > 100 * autotests.goertzel_power(tone, 1600)


def test_audio_both_speakers_ok():
    r = autotests.judge_audio(synth())
    assert r["left"] and r["right"] and r["speaker"] is True and r["mic"] is True


def test_audio_dead_right_speaker_is_found():
    r = autotests.judge_audio(synth(right=False))
    assert r["left"] is True and r["right"] is False and r["speaker"] is False
    assert "left" in r["note"]


def test_audio_no_tone_but_mic_alive():
    r = autotests.judge_audio(synth(left=False, right=False))
    assert r["speaker"] is False and r["mic"] is True


def test_audio_dead_mic_is_digital_silence():
    r = autotests.judge_audio([0] * (autotests.RATE * 7))
    assert r["mic"] is False and r["speaker"] is None


def test_audio_short_recording_is_not_judged():
    assert autotests.judge_audio([1, 2, 3])["speaker"] is None


def test_tone_wav_is_stereo_with_two_separate_tones(tmp_path):
    import wave
    p = str(tmp_path / "t.wav")
    autotests.make_tone_wav(p)
    with wave.open(p) as w:
        assert w.getnchannels() == 2 and w.getframerate() == autotests.RATE


# ------------------------------------------------------------------- webcam
def test_image_analysis(tmp_path):
    from PIL import Image, ImageDraw
    black = tmp_path / "b.jpg"
    Image.new("RGB", (320, 240), (0, 0, 0)).save(black)
    assert autotests.analyze_image(str(black))["ok"] is False
    grey = tmp_path / "g.jpg"
    Image.new("RGB", (320, 240), (120, 120, 120)).save(grey)
    assert autotests.analyze_image(str(grey))["ok"] is False
    real = tmp_path / "r.jpg"
    im = Image.new("RGB", (320, 240), (200, 200, 200))
    d = ImageDraw.Draw(im)
    rnd = random.Random(2)
    for _ in range(80):
        x, y = rnd.randint(0, 300), rnd.randint(0, 220)
        d.rectangle([x, y, x + 15, y + 15], fill=(rnd.randint(0, 255),) * 3)
    im.save(real)
    r = autotests.analyze_image(str(real))
    assert r["ok"] is True and not r.get("blurry")


# ---------------------------------------------------------- keyboard / touchpad
LIBINPUT = """Device:           AT Translated Set 2 keyboard
Capabilities:     keyboard
Scroll methods:   none

Device:           SynPS/2 Synaptics TouchPad
Capabilities:     pointer
Tap-to-click:     disabled
Scroll methods:   *two-finger edge

Device:           Lid Switch
Capabilities:     switch

Device:           Power Button
Capabilities:     keyboard
"""


def test_libinput_parse():
    r = autotests.parse_libinput(LIBINPUT)
    assert r["keyboards"] == 1 and r["touchpads"] == 1 and r["touchpad_tap"] and r["touchpad_scroll2"]


def test_input_finding_flags_missing_touchpad():
    hw = {"input": {"keyboards": 1, "touchpads": 0}}
    assert {f["key"]: f["status"] for f in audit.check_hw(hw, "laptop")}["inputdev"] == "warn"
    assert {f["key"]: f["status"] for f in audit.check_hw(hw, "desktop")}["inputdev"] == "ok"
    ok = {"input": autotests.parse_libinput(LIBINPUT)}
    assert {f["key"]: f["status"] for f in audit.check_hw(ok, "laptop")}["inputdev"] == "ok"


def test_auto_av_flows_into_findings():
    av = {"speaker": False, "mic": True, "webcam": True, "fingerprint": {"found": False}, "auto": True,
          "audio": {"note": "only the left speaker was heard", "snr_left_db": 30, "snr_right_db": 1},
          "camera": {"note": "clear picture"}}
    f = {x["key"]: x for x in audit.check_hw({"av": av}, "laptop")}
    assert f["avtest"]["status"] == "warn" and "only the left" in f["avtest"]["detail"]


# ------------------------------------------------------------------- vision
def test_serial_candidates_and_match():
    text = "LENOVO\nModel: 20XW0055\nS/N: PF3ABC12\nMade in China\nMT: 20XW"
    c = vision.serial_candidates(text)
    assert "PF3ABC12" in c
    assert vision.match_serial(c, "pf3abc12")[0] == "PF3ABC12"
    assert vision.match_serial(["PFSABC12"], "PF3ABC12")[0] == "PFSABC12"       # one OCR slip is tolerated
    assert vision.match_serial(["PFSXBC12"], "PF3ABC12")[0] is None             # two are not
    assert vision.match_serial(["PF3ABCI2"], "PF3ABC12")[0] == "PF3ABCI2"   # I vs 1 slip
    assert vision.match_serial(["ZZ99999"], "PF3ABC12")[0] is None


def test_parse_json_reply_from_chatty_model():
    reply = 'Sure! ```json\n{"scratches": true, "dents": false, "cracks": false, "notes": "deep scratch on lid"}\n```'
    r = vision.parse_json_reply(reply)
    assert r["scratches"] is True and r["dents"] is False and "lid" in r["notes"]
    assert vision.parse_json_reply("no json here") is None
    assert vision.parse_json_reply("<think>x</think>{bad json") is None


def test_vision_model_choice_by_free_ram():
    inst = ["qwen2.5:3b", "qwen2.5vl:3b", "moondream:latest"]
    assert vision.pick_vision_model(inst, 6.0) == "qwen2.5vl:3b"
    assert vision.pick_vision_model(inst, 3.5) == "moondream:latest"
    assert vision.pick_vision_model(inst, 1.5) is None
    assert vision.pick_vision_model(["qwen2.5:3b"], 8.0) is None


def test_photo_summary_and_finding():
    pa = {"model": "qwen2.5vl:3b", "photos": {"Front": {"scratches": True, "dents": False, "cracks": False,
          "missing_screws": False, "torn_seal_stickers": True, "dirty_or_worn": False, "notes": "scratched lid"}}}
    flags, notes = vision.photo_summary(pa)
    assert len(flags) == 2 and notes
    f = {x["key"]: x for x in audit.check_hw({"photoai": pa}, "laptop")}
    assert f["photoai"]["status"] == "warn"
    clean = {"model": "m", "photos": {"Back": {k: False for k in vision.FLAG_LABELS} | {"notes": "ok"}}}
    assert {x["key"]: x["status"] for x in audit.check_hw({"photoai": clean}, "laptop")}["photoai"] == "ok"
    assert {x["key"]: x["status"] for x in audit.check_hw({}, "laptop")}["photoai"] == "na"


def test_sticker_from_ocr_never_accuses():
    raw, manual = make_mocks.build("genuine_new")
    manual.update(sticker_serial="ZZ99999", sticker_source="ocr")
    f = {x["key"]: x["status"] for x in audit.evaluate(raw, manual)["findings"]}
    assert f["sticker"] == "warn"
    manual.update(sticker_serial="7XK3PQ3", sticker_source="ocr")
    assert {x["key"]: x["status"] for x in audit.evaluate(raw, manual)["findings"]}["sticker"] == "ok"
    manual.pop("sticker_source")
    manual["sticker_serial"] = "ZZ99999"
    assert {x["key"]: x["status"] for x in audit.evaluate(raw, manual)["findings"]}["sticker"] == "bad"


@pytest.mark.skipif(not HAS_TESS, reason="tesseract not installed")
def test_ocr_reads_a_sticker_photo(tmp_path):
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (1400, 500), "white")
    d = ImageDraw.Draw(im)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 90)
    d.text((60, 60), "LENOVO 20XW0055", fill="black", font=font)
    d.text((60, 260), "S/N: PF3ABC12", fill="black", font=font)
    path = tmp_path / "Photo_Serial.jpg"
    im.save(path)
    r = vision.read_serial_photo(str(path), "PF3ABC12")
    assert r["matched"] is not None, r


def test_analyze_photos_with_a_fake_vision_server(tmp_path, monkeypatch):
    from PIL import Image
    for k in ("Front", "Back", "Bottom"):
        Image.new("RGB", (400, 300), (90, 90, 90)).save(tmp_path / ("Photo_%s.jpg" % k))
    monkeypatch.setattr(vision, "ollama_models", lambda: ["qwen2.5vl:3b"])
    monkeypatch.setattr(vision, "mem_available_gb", lambda: 6.0)
    monkeypatch.setattr(vision, "describe_photo", lambda p, m, timeout=420: {**{k: False for k in vision.FLAG_LABELS},
                                                                              "dents": "Front" in p, "notes": "n"})
    r = vision.analyze_photos(str(tmp_path), "ABC123")
    assert r["model"] == "qwen2.5vl:3b" and set(r["photos"]) == {"Front", "Back", "Bottom"}
    assert r["photos"]["Front"]["dents"] is True and r["photos"]["Back"]["dents"] is False


# --------------------------------------------------------- text model choice
def test_text_model_depends_on_this_machines_ram():
    inst = ["qwen2.5:3b", "qwen3:8b", "qwen2.5vl:3b", "moondream:latest"]
    assert audit.pick_model(installed=inst, ram=7) == "qwen2.5:3b"
    assert audit.pick_model(installed=inst, ram=16) == "qwen3:8b"
    assert audit.pick_model(installed=["qwen2.5vl:3b", "qwen2.5:3b"], ram=16) == "qwen2.5:3b"
    assert audit.pick_model(installed=["qwen2.5vl:3b"], ram=16) is None


def test_ocr_slip_is_shown_transparently():
    raw, manual = make_mocks.build("genuine_new")
    manual.update(sticker_serial="7XK3PQ3", sticker_source="ocr", sticker_ocr_read="7XKSPQ3")
    f = {x["key"]: x for x in audit.evaluate(raw, manual)["findings"]}
    assert f["sticker"]["status"] == "ok" and "7XKSPQ3" in f["sticker"]["detail"]
