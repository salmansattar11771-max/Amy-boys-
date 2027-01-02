"""Regression tests on sanitized copies of the files from the real 2 Jan 2027 run."""
import csv, json, os, shutil
import pytest

import audit, autotests, batch1, extras, parsers, pro, safeio, toolbox, verify

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "jan02_")


def text(name):
    with open(FIX + name, encoding="utf-8") as fh:
        return fh.read()


def test_product_key_is_masked(tmp_path):
    assert safeio.redact("k ABCDE-FGHIJ-KLMNO-PQRST-UVWXY z") == "k *****-*****-*****-*****-UVWXY z"
    safeio.write(str(tmp_path / "a.json"), '{"msdm_key": "ABCDE-FGHIJ-KLMNO-PQRST-UVWXY"}')
    assert not safeio.KEY.search((tmp_path / "a.json").read_text())


def test_empty_tool_output_never_leaves_a_silent_empty_file(tmp_path, monkeypatch):
    monkeypatch.setattr(toolbox.pro, "cmd", lambda *a, **k: (1, ""))
    row = toolbox.capture(str(tmp_path), "LACT GPU info", ["lact", "cli", "info"], "lact.txt", toolbox.j_lact)
    assert row[1] == "na" and "exit code 1" in row[2] and "khali" in row[2]
    assert (tmp_path / "lact.txt").read_text().startswith("EMPTY: exit code 1")
    row = toolbox.capture(str(tmp_path), "EDID decode", ["edid-decode", "x"], "edid.txt", toolbox.j_edid)
    assert (tmp_path / "edid.txt").stat().st_size > 0


def test_real_intel_gpu_output_is_saved_as_valid_json():
    raw = text("intel_gpu.json")
    with pytest.raises(ValueError):
        json.loads(raw)                                   # the real file had no closing bracket
    assert len(json.loads(toolbox.json_array(raw))) == 5
    status, detail = toolbox.j_gpu(raw)
    assert "IDLE / NO_LOAD" in detail and "MHz reading ghalat" in detail                 # the tool itself reports 0.97 MHz


def test_real_nvme_error_count_and_self_tests():
    results = list(json.loads(text("nvme.json")).values())[0]
    status, detail = toolbox.nvme_status(results)
    assert "error log 1218" in detail and "self-test fail 0" in detail and "Invalid Field" in detail
    assert status == "ok"
    broken = dict(results, **{"error-log": json.dumps({"errors": [{"error_count": 1218, "status_field": 0x4281}]})})
    assert toolbox.nvme_status(broken)[0] == "warn"


def test_real_fwupd_lists_every_failed_check():
    d = parsers.fwupd(text("fwupd.json"))
    assert len(d["failed"]) == 10 and d["hsi"] == 0 and d["total"] == 34
    status, detail = toolbox.j_fwupd(text("fwupd.json"))
    assert "HSI:0" in detail and all(name in detail for name in d["failed"])
    assert "csme11" in detail and "DMA protection" in detail and "live USB" in detail


def test_low_light_webcam_is_not_called_clear(tmp_path):
    from PIL import Image
    im = Image.linear_gradient("L").point(lambda v: v // 6)
    im.save(tmp_path / "dim.png")
    assert "Low light" in autotests.analyze_image(str(tmp_path / "dim.png"))["note"]


@pytest.mark.skipif(not shutil.which("openssl"), reason="no openssl")
def test_real_run_one_story_everywhere_and_signatures(tmp_path):
    folder = tmp_path / "20270102_014919"
    folder.mkdir()
    shutil.copy(FIX + "raw.json", folder / "Raw_Data.json")
    history = tmp_path / "history.csv"
    history.write_text("date,mode,manufacturer,model,serial,score,verdict,folder\n"
                       "2026-12-30,laptop,LENOVO,20LRS0AN00,TESTSERIAL01,90,YES,/old\n")
    assert audit.main(["--no-ai", "--no-vision", "--mock", str(folder / "Raw_Data.json"), "--out", str(folder),
                       "--history", str(history)]) == 0
    shutil.copy(FIX + "nvme.json", folder / "nvme_deep.json")
    keys = str(tmp_path / "keys")
    batch1.apply(str(folder), [], keys, use_ai=False)
    assert extras.sign(str(folder), keys)
    data = extras.merge_manual(str(folder), keys)          # no manual_checks.json: never a bare BUY
    assert data["partial"] and "ADHURA" in data["verdict_text"] and data["manual_status"] == "NOT_RUN"
    assert extras.sign(str(folder), keys)
    assert [f for f in data["findings"] if f["key"] == "selftest"][0]["detail"].endswith("2 test, 2 pass")
    assert "ADHURA" in data["extras"]["advice"]
    passport = json.loads((folder / "passport.json").read_text())
    assert passport["verdict"] == data["verdict"] and passport["manual"] == "NOT_RUN"
    rows = list(csv.reader(open(history)))
    assert rows[0][8:] == extras.HISTORY_EXTRA and "pichla score 90" in rows[2][11]
    page = (tmp_path / "dashboard.html").read_text()
    assert "<th>Warn</th>" in page and "join('\\n')" in page
    assert '"Adhura"' in (tmp_path / "fleet_dashboard.html").read_text()
    assert all(ok for _, ok in verify.check(str(folder)))
    for name in ("report.json", "passport.json"):
        original = (folder / name).read_bytes()
        (folder / name).write_bytes(original.replace(b"2", b"3", 1))
        assert not dict(verify.check(str(folder)))[name]
        (folder / name).write_bytes(original)
    for path in folder.iterdir():
        if path.suffix in (".json", ".md"):
            assert not safeio.KEY.search(path.read_text()), path
