import csv, json, os, shutil
import pytest
from fpdf.bidi import BidiParagraph

import audit, batch1, batch2, extras, forecast, manual_gui as m, more, parsers, report_maker, toolbox, winforensics
from bidi_fix import isolate, wrap

HERE = os.path.dirname(__file__)
REAL = os.path.join(HERE, "fixtures", "lenovo_20261230_raw.json")


def real():
    with open(REAL, encoding="utf-8") as fh:
        return json.load(fh)


def visual(line):
    return BidiParagraph(isolate(line)).get_reordered_string()


def test_real_fixture_is_sanitized():
    text = open(REAL, encoding="utf-8").read()
    assert not any(s in text for s in ("R90TKQ85", "X9HPD2QIP4JL", "W2KS91F101T", "B7V22", "WVD6B"))


def test_real_fixture_verdict_and_notes():
    r = audit.evaluate(real())
    by = {f["key"]: f for f in r["findings"]}
    assert r["verdict"] == "YES" and by["ssd"]["status"] == "ok"       # 1196 error-log entries, media errors 0
    assert "ٹانکی" in by["ram"]["detail"] and "31 Dec 2024" in by["cpu"]["detail"]
    assert "R0VET36W" in by["board"]["detail"] and "سال پرانا" in by["board"]["detail"]
    assert "Fanless / No RPM sensor" in by["thermal"]["detail"]


def test_crash_dumps_are_never_called_clean():
    row = winforensics.annotate(("Windows Black Box", "ok", "x"), 10, 45)
    assert row[1] == "warn" and "dump files 10" in row[2] and "unsafe shutdowns 45" in row[2]
    assert winforensics.annotate(("Windows Black Box", "ok", "x"), 0, 45)[1] == "ok"


def test_ssd_write_skip_and_bluetooth_note():
    rows = {n: d for n, _s, d in extras.hardware_notes(real())}
    assert "read-safe" in rows["SSD write speed"] and "HARD BLOCKED" in rows["Bluetooth"]


def test_unplugged_ethernet(tmp_path):
    (tmp_path / "enp3s0").mkdir()
    (tmp_path / "enp3s0" / "carrier").write_text("0\n")
    assert "not plugged in" in extras.nic_checks(str(tmp_path))[0][2]


def test_cable_question_only_for_ethernet_errors():
    def ask(stats):
        return forecast.questions({"rows": [list(more.net_by_interface(stats))]})
    assert not any("تار لگا کر" in q for q in ask({"enp3s0": ("", False), "wlp2s0": ("rx_errors: 469", True)}))
    assert any("تار لگا کر" in q for q in ask({"enp3s0": ("rx_errors: 469", True)}))


def test_live_usb_fwupd_fails_are_separated():
    text = json.dumps({"HostSecurityId": "HSI:1", "SecurityAttributes": [
        {"Name": "Linux kernel lockdown", "Flags": []}, {"Name": "Linux kernel", "Flags": []}]})
    status, detail = toolbox.j_fwupd(text)
    assert status == "ok" and "live USB" in detail


def test_hsi_zero_same_in_both_paths(monkeypatch):
    monkeypatch.setattr(extras, "cmd", lambda *a, **k: (0, "Host Security ID: HSI:0! (v2.0)"))
    j = toolbox.j_fwupd(json.dumps({"HostSecurityId": "HSI:0!", "SecurityAttributes": []}))
    assert "HSI:0" in extras.firmware_check()[2] and "HSI:0" in j[1] and "None" not in j[1]


def test_setup_never_prompts_or_upgrades_from_cache():
    text = open("setup.sh").read()
    assert "add-apt-repository -y" in text and '"${new[@]}"' in text and "--no-upgrade" in text
    assert "--no-models" in open("run.sh").read()


def test_ramtest_skips_when_ram_is_low():
    assert audit.ramtest_mb("MemAvailable: 200000 kB") == 0


# The 2 Jan strings (43.7/49.3 etc.) are typed by hand: that run's files were never attached.
BROKEN = [("بیٹری: 42.01 / 36.01 Wh", ["42.01 / 36.01 Wh"]),
          ("USB اسپیڈز: 480M, 5000M", ["480M, 5000M"]),
          ("کل 8 GB۔ 4 GB + 4 GB LPDDR3 1867 MT/s (Samsung)", ["4 GB + 4 GB LPDDR3 1867 MT/s (Samsung)"]),
          ("لکھا: 3.0 TB | سائیکل: 200 | آورز: 3058 | استعمال: 5%", ["3.0 TB", "200", "3058", "5%"]),
          ("کی بورڈ: 1 | ٹچ پیڈ: 7", ["1", "7"]),
          ("آواز بائیں 43.7 dB، دائیں 49.3 dB ہے", ["43.7 dB", "49.3 dB"])]


@pytest.mark.parametrize("text,tokens", BROKEN)
def test_broken_strings_even_when_wrapped(text, tokens):
    shown = "\n".join(visual(line) for line in wrap(text, 30, len).split("\n"))
    for t in tokens:
        for word in t.split(" + "):
            assert word in shown or all(w in shown for w in word.split()), (t, shown)


def test_wrap_keeps_number_with_unit_and_page10_wording():
    assert "3.0 TB" in wrap("ڈرائیو پر لکھا 3.0 TB ہے", 5, len)
    src = open("Audit/report_maker.py", encoding="utf-8").read()
    assert "کیمرے سے" in src and "کیمرے مرے" not in src


def make(tmp_path, monkeypatch=None):
    folder = tmp_path / "20270102_000000"
    folder.mkdir()
    shutil.copy(REAL, folder / "Raw_Data.json")
    assert audit.main(["--no-ai", "--no-vision", "--mock", str(folder / "Raw_Data.json"), "--out", str(folder),
                       "--history", str(tmp_path / "history.csv")]) == 0
    batch1.apply(str(folder), [("Windows Black Box", "ok", "x")], str(tmp_path / "keys"), use_ai=False)
    return folder


@pytest.mark.skipif(not shutil.which("openssl"), reason="no openssl")
def test_all_artifacts_agree_and_sauda_sheet_renders(tmp_path, monkeypatch):
    folder = make(tmp_path)
    s = m.Session(str(folder))
    for key, item in s.items.items():
        if item["status"] != "NOT_PRESENT":
            s.record(key, "FAIL" if key == "keyboard" else "PASS")
    data = extras.merge_manual(str(folder), str(tmp_path / "keys"))
    seen, real_norm = [], report_maker.UrduPDF.normalize_text
    monkeypatch.setattr(report_maker.UrduPDF, "normalize_text", lambda self, t: (seen.append(t), real_norm(self, t))[1])
    assert report_maker.main(["--report", str(folder / "report.json")]) == 0
    monkeypatch.setattr(extras, "HERE", str(tmp_path))
    assert extras.sign(str(folder), str(tmp_path / "keys"))
    assert any("سودا شیٹ" in t for t in seen)
    assert data["verdict"] == "NO" and data["extras"]["risk"] == "High"
    assert data["verdict_text"] in (folder / "Hardware_Report_Ultra.md").read_text()
    assert data["verdict_text"] in (folder / "Extras.md").read_text()
    assert json.loads((folder / "passport.json").read_text())["risk"] == "High"
    assert list(csv.reader(open(tmp_path / "history.csv")))[1][6] == "NO"
    assert "<td>NO</td><td>Fail</td>" in (tmp_path / "dashboard.html").read_text()
    assert '"status": "Fail"' in (tmp_path / "fleet_dashboard.html").read_text()
    pdf = list(folder.glob("*.pdf"))
    assert len(pdf) == 1 and extras.verify(str(pdf[0]), str(folder / "shop_public.pem"))
    assert extras.verify(str(folder / "report.json"), str(folder / "shop_public.pem"))
    for name in ("manual_checks.json", "Passport_QR.png", "QR_Code.png"):
        assert (folder / name).exists()
    assert not list(tmp_path.glob("Manual_*"))


def test_not_present_ports(tmp_path):
    for d in ("sys/class/drm", "sys/class/net"):
        (tmp_path / d).mkdir(parents=True)
    assert m.absent_ports(str(tmp_path)) == ["hdmi", "ethernet"]
    assert m.absent_ports(str(tmp_path / "nothing")) == []


def test_serial_mismatch_and_computrace_menu(tmp_path, monkeypatch):
    assert m.check_serial_note("PASS", "ABC999", "ABC123") == "FAIL"
    assert m.check_serial_note("PASS", "abc-123", "ABC123") == "PASS"
    monkeypatch.setattr(m, "ACTIONS", {})
    monkeypatch.setattr(m, "absent_ports", lambda: [])

    def ask(prompt):
        if prompt.startswith("Computrace"):
            return "3"
        return "" if "likhein" in prompt else "ha"
    s = m.run_cli(m.Session(str(tmp_path)), ask, lambda _t: None)
    assert s.items["computrace"]["status"] == "FAIL" and "Enabled" in s.items["computrace"]["note"]
    assert s.items["computrace"]["time"]


def test_gui_typing_text_is_not_saved_and_fail_asks_note(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    from tkinter import simpledialog
    try:
        tk.Tk().destroy()
    except tk.TclError:
        pytest.skip("no display")
    monkeypatch.setattr(m, "absent_ports", lambda: [])
    monkeypatch.setattr(simpledialog, "askstring", lambda *a, **k: "toota")
    real_loop = tk.Tk.mainloop

    def find(w, cls):
        for c in w.winfo_children():
            if isinstance(c, cls):
                yield c
            yield from find(c, cls)

    def drive(self, n=0):
        def go():
            buttons = {b.cget("text"): b for b in find(self, tk.Button)}
            buttons["FAIL"].invoke()
            buttons["PASS"].invoke()
            typing = [e for e in find(self, tk.Entry) if e.cget("bg") == "#fff8dc"][0]
            typing.insert(0, "SECRET123")
            for _ in range(len(m.tests_for("laptop")) - 2):
                buttons["PASS"].invoke()
        self.after(50, go)
        real_loop(self, n)
    monkeypatch.setattr(tk.Tk, "mainloop", drive)
    s = m.run_gui(m.Session(str(tmp_path)))
    assert s.items["dead_pixel"]["note"] == "toota"
    assert "SECRET123" not in (tmp_path / "manual_checks.json").read_text()


def test_battery_and_usb_text_from_real_data():
    by = {f["key"]: f["detail"] for f in audit.evaluate(real())["findings"]}
    assert "42.01 Wh" in by["battery"] and "36.01 Wh" in by["battery"]
    assert "480M, 5000M" in by["ports"] and "[8 |" not in by["ports"]


def test_headless_skip_flags_and_step_numbers():
    text = open("run.sh").read()
    assert "--skip-manual | --non-interactive | --no-interactive) AUTO=1 CHECKS=0" in text
    assert text.index('say "STEP 5/6') < text.index('if [ "$AUTO" -eq 0 ]; then\necho "Phone se')
    manual = open("manual.sh").read()
    assert all(flag in manual for flag in ("--auto", "--urdu", "--deep-tools", "--checks", "--lock-check"))
