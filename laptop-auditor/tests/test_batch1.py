import json
import os

import audit
import batch1

RAW = json.load(open(os.path.join(os.path.dirname(__file__), "..", "mock_data", "used_ok", "raw.json")))


def rep(score=95, verdict="YES", **st):
    return {"score": score, "verdict": verdict, "findings": [{"key": k, "status": v} for k, v in st.items()]}


def test_risk_levels():
    clean = dict(RAW, os_minidumps=0)
    assert batch1.risk(rep(), clean, [])[0] == "Low"
    assert batch1.risk(rep(sticker="warn"), clean, [])[0] == "Medium"
    assert batch1.risk(rep(), dict(RAW, os_minidumps=12), [])[0] == "High"
    assert batch1.risk(rep(verdict="NO"), clean, [])[0] == "High"
    assert batch1.risk(rep(mfgdate="bad"), clean, [])[0] == "High"


def test_swaps():
    assert batch1.diff_hardware(RAW, RAW) == []
    assert "SSD" in batch1.diff_hardware(RAW, dict(RAW, smart="", nvme_smart=""))
    assert "RAM" in batch1.diff_hardware(RAW, dict(RAW, dmi_memory=""))


def test_signed_qr(tmp_path):
    text = batch1.signed_payload({"score": 80}, str(tmp_path))
    pub = str(tmp_path / "shop_public.pem")
    assert batch1.verify_payload(text, pub)
    assert not batch1.verify_payload(text.replace("80", "99", 1), pub)


def test_ai_mocked(monkeypatch):
    monkeypatch.setattr(audit, "ram_gb", lambda: 8)
    monkeypatch.setattr(audit, "pick_model", lambda: "qwen2.5:3b")
    monkeypatch.setattr(audit, "_ollama", lambda *a, **k: {"response": "Theek hai"})
    assert batch1.ai_text("Low", ["x"]) == "Theek hai"
    monkeypatch.setattr(audit, "ram_gb", lambda: 2)
    assert batch1.ai_text("Low", ["x"]) is None
