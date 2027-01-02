import json

import batch1
import manual_gui as m


def test_desktop_has_no_laptop_checks():
    keys = [t[0] for t in m.tests_for("desktop")]
    assert "charger" not in keys and "hinge" not in keys and "screen" in keys


def test_summary():
    assert m.summary({"a": "PASS"})[0] == "PASS"
    assert m.summary({"a": "PASS", "b": "SKIP"})[0] == "ADHURA"
    assert m.summary({"a": "FAIL", "b": "PASS"})[0] == "FAIL"
    assert m.summary({})[0] == "ADHURA"


def test_report_files(tmp_path):
    path = m.save_report(str(tmp_path), "laptop", {"screen": "PASS"})
    assert open(path, "rb").read(4) == b"%PDF"
    assert json.loads((tmp_path / "manual_results.json").read_text())["verdict"] == "PASS"


def test_auto_rows(tmp_path):
    (tmp_path / "report.json").write_text('{"findings": [{"name": "CPU", "status": "OK"}], "extras": {"rows": [["X", "bad", ""]]}}')
    assert m.auto_rows(str(tmp_path)) == [("PASS", "CPU"), ("FAIL", "X")]


def test_power(tmp_path):
    (tmp_path / "AC").mkdir()
    (tmp_path / "AC" / "online").write_text("1\n")
    assert "CONNECTED" in m.power_text(str(tmp_path))


def test_firmware_settings_do_not_raise_risk():
    rep = {"score": 100, "verdict": "YES", "findings": []}
    assert batch1.risk(rep, {}, [("fwupd security", "warn", "")])[0] == "Low"
