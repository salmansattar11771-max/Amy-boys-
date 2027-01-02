import csv, json, re, shutil
import pytest
from fpdf.bidi import BidiParagraph

import audit, batch1, extras, manual_gui as m, more, report_maker
from bidi_fix import isolate

KEYS = [t[0] for t in m.tests_for("laptop")]


@pytest.fixture(autouse=True)
def same_ports_on_every_machine(monkeypatch):
    monkeypatch.setattr(m, "absent_ports", lambda root="/": [])      # CI runners have no HDMI


def answers(values):
    it = iter(values)
    return lambda _prompt: next(it)


def status(s):
    return {k: v["status"] for k, v in s.items.items()}


def test_polarity_and_invalid():
    assert m.parse_answer("ha") == "PASS" and m.parse_answer("Nahi") == "FAIL"
    assert m.parse_answer("") == "SKIPPED_BY_USER" and m.parse_answer("x") is None


def test_desktop_has_no_laptop_checks():
    keys = [t[0] for t in m.tests_for("desktop")]
    assert "charger" not in keys and "hinge" not in keys and "dead_pixel" in keys


def test_cli_reprompt_and_ctrl_c_never_passes(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "ACTIONS", {})

    def ask(prompt, it=iter(["x", "na", "toota"])):
        try:
            return next(it)
        except StopIteration:
            raise KeyboardInterrupt
    s = m.run_cli(m.Session(str(tmp_path)), ask, lambda _t: None)
    assert s.interrupted and s.items["dead_pixel"]["status"] == "FAIL" and s.items["dead_pixel"]["note"] == "toota"
    assert set(list(status(s).values())[1:]) == {"NOT_TESTED"}


def test_eof_never_passes(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "ACTIONS", {})

    def ask(_):
        raise EOFError
    assert "PASS" not in status(m.run_cli(m.Session(str(tmp_path)), ask, lambda _t: None)).values()


def test_gui_close_never_passes(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    try:
        tk.Tk().destroy()
    except tk.TclError:
        pytest.skip("no display")
    real = tk.Tk.mainloop

    def close(self, n=0):
        self.after(50, lambda: self.tk.call("wm", "protocol", self._w, "WM_DELETE_WINDOW") and
                   self.tk.eval(self.tk.call("wm", "protocol", self._w, "WM_DELETE_WINDOW")))
        real(self, n)
    monkeypatch.setattr(tk.Tk, "mainloop", close)
    s = m.run_gui(m.Session(str(tmp_path)))
    assert s.interrupted and set(status(s).values()) == {"NOT_TESTED"}


def make_folder(tmp_path):
    folder = tmp_path / "20270102_000000"
    folder.mkdir()
    (folder / "Raw_Data.json").write_text("{}")
    (folder / "report.json").write_text(json.dumps({
        "meta": {"serial": "X", "model": "M", "date": "2027-01-02", "mode": "laptop", "mode_name": "L",
                 "chassis": "c", "manufacturer": "a"}, "score": 100, "verdict": "YES",
        "verdict_text": "a", "reason": "r", "coverage": 80, "value_lines": [], "findings": [], "hidden": [],
        "manual_lines": [], "disclaimer": "d", "raw_sha256": "0" * 64}))
    (tmp_path / "history.csv").write_text(
        "date,mode,manufacturer,model,serial,score,verdict,folder\n2027,laptop,a,b,X,100,YES,%s\n" % folder)
    keys = str(tmp_path / "keys")
    batch1.apply(str(folder), [], keys, use_ai=False)
    return folder, keys


@pytest.mark.skipif(not shutil.which("openssl"), reason="no openssl")
@pytest.mark.parametrize("key,verdict,limit", [("keyboard", "NO", 64), ("body", "NEG", 89)])
def test_manual_fail_changes_final_verdict_everywhere(tmp_path, key, verdict, limit):
    folder, keys = make_folder(tmp_path)
    s = m.Session(str(folder))
    for k in KEYS:
        s.record(k, "FAIL" if k == key else "PASS")
    data = extras.merge_manual(str(folder), keys)
    data = extras.merge_manual(str(folder), keys)      # running twice must not punish twice
    assert data["verdict"] == verdict and data["score"] <= limit and data["auto"]["score"] == 100
    assert len([f for f in data["findings"] if f["key"] == "m_" + key]) == 1
    passport = json.loads((folder / "passport.json").read_text())
    assert passport["verdict"] == verdict and passport["score"] == data["score"]
    assert list(csv.reader(open(tmp_path / "history.csv")))[1][6] == verdict
    assert "NEGOTIATE" in (folder / "Extras.md").read_text() or verdict == "NO"
    assert report_maker.VERDICT_EN[verdict] in report_maker.build_qr_payload(data)


@pytest.mark.skipif(not shutil.which("openssl"), reason="no openssl")
def test_skip_manual_is_marked_incomplete_and_no_second_folder(tmp_path):
    folder, keys = make_folder(tmp_path)
    assert m.main(["--folder", str(folder), "--skip"]) == 0
    data = extras.merge_manual(str(folder), keys)
    assert "ADHURA" in data["verdict_text"] and data["coverage"] < 80 and not data["manual_complete"]
    assert not list(tmp_path.glob("Manual_*")) and not list(folder.glob("*.pdf"))


def test_run_sh_order_and_single_pdf():
    text = open("run.sh").read()
    assert text.index('extras.py" "$REPORTS" "${EXTRA') < text.index("manual_gui.py") < \
        text.index("--merge-manual") < text.index("report_maker.py") < text.index("--finalize")
    assert text.count("report_maker.py") == 1 and "--checks" in open("manual.sh").read()


@pytest.mark.parametrize("token", ["42.01", "36.01", "43.7", "49.3", "480M, 5000M", "4 GB + 4 GB", "47.0°C", "R90TKQ85"])
def test_ltr_tokens_survive_rtl(token):
    assert token in BidiParagraph(isolate("بیٹری %s ہے" % token)).get_reordered_string()


def test_ssd_age_is_days_not_impossible_years():
    p = {"bios_date": None, "edid": None, "battery": {"date": "2019-01-01"}, "ssd": {"hours": 3056}, "cpu": {"model": ""}}
    text = audit.check_mfgdate(p, {})["detail"]
    assert "127 دن" in text and "10.3" not in text


def test_ramtest_size():
    assert audit.ramtest_mb("MemAvailable:  6291456 kB") == 1024
    assert audit.ramtest_mb("MemAvailable:  1048576 kB") == 128
    assert "1024 MB" in audit.check_ramtest({"ramtest": "Done ok", "ramtest_mb": 1024})["detail"]


def test_network_errors_name_the_interface():
    name, st, detail = more.net_by_interface(
        {"enp3s0": ("", False), "wlp2s0": ("rx_errors: 469", True)}, "wlp2s0: Link is Down")
    assert st == "warn" and "wlp2s0: errors 469" in detail and "enp3s0: errors 0, link drop 0 (cable" in detail


def test_power(tmp_path):
    (tmp_path / "AC").mkdir()
    (tmp_path / "AC" / "online").write_text("1\n")
    assert "CONNECTED" in m.power_text(str(tmp_path))


def test_firmware_settings_do_not_raise_risk():
    rep = {"score": 100, "verdict": "YES", "findings": []}
    assert batch1.risk(rep, {}, [("fwupd security", "warn", "")])[0] == "Low"


def test_buyer_notes():
    p = {"cpu": {"model": "Intel(R) Core(TM) i5-7Y54 CPU"}, "ram": [{"speed": "LPDDR3 1867"}]}
    assert [k for k, _ in audit.buyer_notes(p)] == ["ram", "cpu", "cpu"]
    assert audit.buyer_notes({"cpu": {"model": "i5-8250U"}, "ram": []}) == []
