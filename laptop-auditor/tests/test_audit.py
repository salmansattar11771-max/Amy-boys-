# -*- coding: utf-8 -*-
import json
import os
import subprocess
import sys

import pytest

import audit
import make_mocks

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run_scenario(name, hw=None):
    raw, manual = make_mocks.build(name)
    return audit.evaluate(raw, manual, hw or {}), raw, manual


def status_of(result, key):
    return {f["key"]: f["status"] for f in result["findings"]}[key]


# ----------------------------------------------------------------- parsers
def test_is_placeholder():
    for v in ("To Be Filled By O.E.M.", "Default string", "", "None", "0123456789", "00000000"):
        assert audit.is_placeholder(v), v
    assert not audit.is_placeholder("7XK3PQ3")


def test_parse_ram_two_sticks():
    raw, _ = make_mocks.build("genuine_new")
    sticks = audit.parse_ram(raw["dmi_memory"])
    assert len(sticks) == 2 and sticks[0]["size_mb"] == 8192 and sticks[0]["manufacturer"] == "Samsung"


def test_parse_nvme_smart():
    raw, _ = make_mocks.build("repaired_fraud")
    s = audit.parse_smart(raw["smart"])
    assert s["hours"] == 4120 and s["cycles"] == 612 and s["pct_used"] == 41 and s["unsafe"] == 233
    assert round(s["tb_written"]) == 88


def test_parse_sata_smart():
    text = """Device Model:     Samsung SSD 860 EVO 500GB
Serial Number:    S3Z2NB0K123456A
ID# ATTRIBUTE_NAME          FLAG     VALUE WORST THRESH TYPE      UPDATED  WHEN_FAILED RAW_VALUE
  5 Reallocated_Sector_Ct   0x0033   100   100   010    Pre-fail  Always       -       3
  9 Power_On_Hours          0x0032   097   097   000    Old_age   Always       -       12345
 12 Power_Cycle_Count       0x0032   099   099   000    Old_age   Always       -       777
177 Wear_Leveling_Count     0x0013   090   090   000    Pre-fail  Always       -       55
187 Reported_Uncorrect      0x0032   100   100   000    Old_age   Always       -       0
241 Total_LBAs_Written      0x0032   099   099   000    Old_age   Always       -       100000000000
"""
    s = audit.parse_smart(text)
    assert s["hours"] == 12345 and s["cycles"] == 777 and s["realloc"] == 3
    assert s["pct_used"] == 10 and s["model"].startswith("Samsung") and round(s["tb_written"]) == 51


def test_parse_edid_roundtrip():
    e = audit.parse_edid(make_mocks.make_edid("BOE", 2023, 40, "NE140FHM-N61"))
    assert (e["vendor"], e["week"], e["year"], e["name"]) == ("BOE", 40, 2023, "NE140FHM-N61")
    assert e["checksum_ok"] is True and e["res"] == (1920, 1080)
    assert audit.parse_edid("zz") is None and audit.parse_edid("00" * 128) is None


def test_parse_battery_sysfs_only():
    ue = ("POWER_SUPPLY_NAME=BAT0\nPOWER_SUPPLY_ENERGY_FULL_DESIGN=50000000\n"
          "POWER_SUPPLY_ENERGY_FULL=40000000\nPOWER_SUPPLY_CYCLE_COUNT=321\n")
    b = audit.parse_battery("", ue)
    assert b["present"] and b["health"] == 80.0 and b["cycles"] == 321


def test_parse_battery_absent():
    assert audit.parse_battery("", "") == {"present": False}


def test_parse_temps_and_fans():
    t = make_mocks.sensors(97, fan=3100)
    assert max(audit.parse_temps(t)) == 97.0
    assert audit.parse_fans(t) == [3100]


# ---------------------------------------------------------------- scenarios
def test_genuine_new_is_clean():
    r, _, _ = run_scenario("genuine_new")
    bad = [f["key"] for f in r["findings"] if f["status"] == "bad"]
    assert bad == []
    assert r["verdict"] == "YES" and r["score"] >= 90


def test_used_ok_is_buyable_but_not_new():
    r, _, _ = run_scenario("used_ok")
    assert r["verdict"] == "YES"
    assert status_of(r, "ssd") == "ok"          # honest used laptop, not claimed new


def test_fraud_is_caught():
    r, _, _ = run_scenario("repaired_fraud")
    for key in ("serial", "ssd", "battery", "board", "thermal", "charger", "ramtest"):
        assert status_of(r, key) == "bad", key
    assert r["verdict"] == "NO" and r["score"] < 50


def test_no_battery_does_not_crash():
    r, _, _ = run_scenario("desktop_no_battery")
    assert r["mode"] == "desktop"                       # no battery + unknown chassis -> desktop
    assert "battery" not in {f["key"] for f in r["findings"]}
    assert r["verdict"] == "NA"                          # too little data to judge


def test_laptop_without_battery_is_na_row():
    raw, manual = make_mocks.build("genuine_new")
    raw["upower"], raw["battery_uevent"] = "", ""
    manual = {k: v for k, v in manual.items()}
    r = audit.evaluate(raw, manual, mode="laptop")
    assert status_of(r, "battery") == "na"


def test_vm_is_not_judged():
    raw, manual = make_mocks.build("genuine_new")
    raw["lscpu"] += "Hypervisor vendor:                  KVM\n"
    r = audit.evaluate(raw, manual)
    assert r["verdict"] == "NA"


def test_new_claim_checks_ssd_hours():
    raw, manual = make_mocks.build("used_ok")
    manual["claimed_condition"] = "new"
    assert status_of(audit.evaluate(raw, manual), "ssd") == "bad"


def test_charger_rules():
    raw, manual = make_mocks.build("genuine_new")
    manual.update(charger_watt=45, required_watt=65)
    assert status_of(audit.evaluate(raw, manual), "charger") == "bad"
    manual.update(charger_watt=65)
    assert status_of(audit.evaluate(raw, manual), "charger") == "ok"
    manual.update(charger_watt=None, required_watt=None)
    assert status_of(audit.evaluate(raw, manual), "charger") == "ok"        # plugged in and charging = works
    raw["ac_uevent"] = "POWER_SUPPLY_ONLINE=0\n"
    assert status_of(audit.evaluate(raw, manual), "charger") == "na"        # not plugged in: cannot judge


def test_sticker_mismatch_is_bad():
    raw, manual = make_mocks.build("genuine_new")
    manual["sticker_serial"] = "ABC1234"
    assert status_of(audit.evaluate(raw, manual), "sticker") == "bad"
    manual["sticker_serial"] = "7xk3-pq3"        # case and dashes ignored
    assert status_of(audit.evaluate(raw, manual), "sticker") == "ok"


def test_windows_key_logic_is_only_a_suspicion():
    r, _, _ = run_scenario("repaired_fraud")
    assert status_of(r, "windows") == "warn"      # never 'bad': cannot prove a crack from Linux


def test_hw_results_flow_into_findings():
    hw = {"screen": {"defects": True}, "keyboard": {"missing_keys": ["A", "S", "D", "F"], "scroll": True, "middle_click": False},
          "av": {"speaker": True, "mic": False, "webcam": True, "fingerprint": {"found": False}}}
    r, _, _ = run_scenario("genuine_new", hw)
    assert status_of(r, "screen") == "bad" and status_of(r, "keyboard") == "bad" and status_of(r, "avtest") == "warn"


def test_value_calculator():
    r, _, manual = run_scenario("repaired_fraud")
    v = audit.value_calc(r["findings"], manual)
    assert v["total_pct"] > 30 and v["fair"] < manual["base_price"] and v["over"] > 0
    manual["base_price"] = None
    assert audit.value_calc(r["findings"], manual)["fair"] is None


# ------------------------------------------------------------------ report
def test_markdown_has_table_and_four_sections():
    raw, manual = make_mocks.build("repaired_fraud")
    d = audit.build_report(raw, manual, {})
    md = audit.render_markdown(d)
    assert "| پرزہ | حیثیت | تفصیل (اصل نمبرز کے ساتھ) | خطرے کی سطح |" in md
    for n in ("1)", "2)", "3)", "4)"):
        assert "## " + n in md
    assert "HARGIZ NA KHAREEDEN" in md and "قانونی ثبوت نہیں" in md


def test_cli_end_to_end_without_ai(tmp_path):
    cmd = [sys.executable, os.path.join(ROOT, "Audit", "audit.py"), "--no-ai", "--out", str(tmp_path),
           "--mock", os.path.join(ROOT, "mock_data", "repaired_fraud", "raw.json"),
           "--manual", os.path.join(ROOT, "mock_data", "repaired_fraud", "manual.json")]
    r = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, "AUDIT_TODAY": "2026-12-12"})
    assert r.returncode == 0, r.stderr
    for f in ("Hardware_Report_Ultra.md", "report.json", "Raw_Data.json"):
        assert (tmp_path / f).exists()
    assert json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))["verdict"] == "NO"


def test_ai_failure_is_not_fatal(monkeypatch):
    monkeypatch.setattr(audit, "OLLAMA_URL", "http://127.0.0.1:9")     # nothing listens there
    r, raw, manual = run_scenario("genuine_new")
    assert audit.ai_explain(r, manual, audit.meta_of(r["parsed"], raw)) is None


def test_ai_text_is_used_when_available(monkeypatch):
    monkeypatch.setattr(audit, "ensure_ollama", lambda: True)
    monkeypatch.setattr(audit, "pick_model", lambda forced=None: "qwen3:8b")
    monkeypatch.setattr(audit, "_ollama", lambda *a, **k: {"response": "<think>x</think>خلاصہ ٹھیک ہے"})
    r, raw, manual = run_scenario("genuine_new")
    txt = audit.ai_explain(r, manual, audit.meta_of(r["parsed"], raw))
    assert "خلاصہ ٹھیک ہے" in txt and "<think>" not in txt


def test_mock_files_are_up_to_date():
    """mock_data/<name>/raw.json must match make_mocks.py (run: python3 mock_data/make_mocks.py)."""
    for name in make_mocks.SCENARIOS:
        raw, _ = make_mocks.build(name)
        with open(os.path.join(ROOT, "mock_data", name, "raw.json"), encoding="utf-8") as fh:
            assert json.load(fh) == json.loads(json.dumps(raw)), name


@pytest.mark.parametrize("script", ["run.sh", "setup.sh"])
def test_shell_syntax(script):
    r = subprocess.run(["bash", "-n", os.path.join(ROOT, script)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


# ---------------------------------------------------------------- desktop mode
def test_detect_mode():
    raw, _ = make_mocks.build("genuine_new")
    assert audit.detect_mode(raw) == "laptop"
    for kind, want in (("Desktop", "desktop"), ("Mini Tower", "desktop"), ("All In One", "desktop"),
                       ("Convertible", "laptop"), ("Portable", "laptop")):
        raw["dmi_chassis"] = make_mocks.chassis(kind)
        assert audit.detect_mode(raw) == want, kind
    raw["dmi_chassis"] = make_mocks.chassis("Other")     # unknown type: decided by the battery
    assert audit.detect_mode(raw) == "laptop"            # battery present
    raw["upower"], raw["battery_uevent"] = "", ""
    assert audit.detect_mode(raw) == "desktop"
    assert audit.detect_mode(raw, {"mode": "laptop"}) == "laptop"      # manual override wins


def test_desktop_ok_has_no_laptop_rows_and_is_buyable():
    r, _, _ = run_scenario("desktop_ok")
    keys = {f["key"] for f in r["findings"]}
    assert r["mode"] == "desktop" and not ({"battery", "charger", "display"} & keys)
    assert status_of(r, "serial") == "warn"              # placeholders on a white-box PC: suspicion only
    assert status_of(r, "board") == "ok"
    assert r["verdict"] == "YES"


def test_desktop_fraud_is_caught_on_both_disks():
    r, _, _ = run_scenario("desktop_fraud")
    assert status_of(r, "ssd") == "bad" and status_of(r, "ssd2") == "bad" and status_of(r, "thermal") == "bad"
    assert r["verdict"] == "NO"


def test_same_placeholders_are_worse_on_a_laptop():
    raw, manual = make_mocks.build("desktop_ok")
    raw["dmi_board"] = make_mocks.dmi_board("Default string", "Default string", "Default string")
    assert status_of(audit.evaluate(raw, manual, mode="desktop"), "serial") == "warn"
    assert status_of(audit.evaluate(raw, manual, mode="laptop"), "serial") == "bad"


def test_desktop_questions_and_value_cuts():
    r, _, manual = run_scenario("desktop_fraud")
    labels = {f["key"]: f["purza"] for f in r["findings"]}
    assert "پاور سپلائی" in labels["q3"] and "ہنجز" not in labels["q2"]
    v = audit.value_calc(r["findings"], manual, "desktop")
    assert any("پاور سپلائی" in why for _pct, why in v["cuts"])


def test_desktop_ignores_trackpad_and_missing_webcam():
    hw = {"keyboard": {"missing_keys": [], "scroll": False, "middle_click": False},
          "av": {"speaker": True, "mic": True, "webcam": False, "fingerprint": {"found": False}}}
    f = {x["key"]: x["status"] for x in audit.check_hw(hw, "desktop")}
    assert f["keyboard"] == "ok" and f["avtest"] == "ok"
    f = {x["key"]: x["status"] for x in audit.check_hw(hw, "laptop")}
    assert f["keyboard"] == "warn" and f["avtest"] == "warn"


def test_internal_disks_skip_the_live_usb(monkeypatch):
    out = ('NAME="sda" TYPE="disk" TRAN="usb" RM="1"\nNAME="sdb" TYPE="disk" TRAN="sata" RM="0"\n'
           'NAME="nvme0n1" TYPE="disk" TRAN="nvme" RM="0"\nNAME="loop0" TYPE="loop" TRAN="" RM="0"\n')
    monkeypatch.setattr(audit, "sh", lambda cmd, timeout=30: out)
    assert audit.internal_disks() == ["/dev/nvme0n1", "/dev/sdb"]
    assert audit.find_disk() == "/dev/nvme0n1"


def test_cli_mode_flag_and_report_mentions_mode(tmp_path):
    base = os.path.join(ROOT, "mock_data", "desktop_ok")
    cmd = [sys.executable, os.path.join(ROOT, "Audit", "audit.py"), "--no-ai", "--out", str(tmp_path),
           "--mock", os.path.join(base, "raw.json"), "--manual", os.path.join(base, "manual.json"), "--mode", "desktop"]
    r = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, "AUDIT_TODAY": "2026-12-12"})
    assert r.returncode == 0, r.stderr
    md = (tmp_path / "Hardware_Report_Ultra.md").read_text(encoding="utf-8")
    assert "ڈیسک ٹاپ" in md


# ------------------------------------------------------------- advanced checks
def mutate(name, **changes):
    raw, manual = make_mocks.build(name)
    raw.update(changes)
    return raw, manual


def test_smart_health_flags():
    raw, manual = make_mocks.build("genuine_new")
    raw["smart"] = raw["smart"].replace("PASSED", "FAILED!")
    assert status_of(audit.evaluate(raw, manual), "ssd") == "bad"
    raw, manual = make_mocks.build("genuine_new")
    raw["smart"] = raw["smart"].replace("0x00", "0x04")
    assert status_of(audit.evaluate(raw, manual), "ssd") == "bad"
    raw, manual = make_mocks.build("genuine_new")
    raw["smart"] = make_mocks.nvme_smart(12, 20, 0, 3, 1.2, spare=8)
    assert status_of(audit.evaluate(raw, manual), "ssd") == "bad"


def test_selftest():
    assert status_of(run_scenario("genuine_new")[0], "selftest") == "ok"
    assert status_of(run_scenario("repaired_fraud")[0], "selftest") == "bad"
    raw, manual = mutate("genuine_new", selftest="")
    assert status_of(audit.evaluate(raw, manual), "selftest") == "na"
    raw, manual = mutate("genuine_new", selftest="# 1  Short offline  Self-test routine in progress  50%  12  -")
    assert status_of(audit.evaluate(raw, manual), "selftest") == "na"


def test_cpu_launch_year():
    for model, year in (("11th Gen Intel(R) Core(TM) i5-1145G7 @ 2.60GHz", 2020), ("Intel(R) Core(TM) i7-8550U CPU", 2017),
                        ("Intel(R) Core(TM) i5-10210U CPU", 2019), ("Intel(R) Core(TM) i5-6200U CPU", 2015),
                        ("Intel(R) Core(TM) i7-12700H", 2021), ("AMD Ryzen 5 3600 6-Core Processor", 2019),
                        ("Intel(R) Celeron(R) N4020", None)):
        assert audit.cpu_launch_year(model) == year, model


def test_claim_older_than_cpu_is_impossible():
    raw, manual = make_mocks.build("genuine_new")
    manual["claimed_year"] = 2019                       # 11th Gen CPU did not exist in 2019
    r = audit.evaluate(raw, manual)
    assert status_of(r, "mfgdate") == "bad"


def test_bios_older_than_cpu_launch_is_suspicious():
    raw, manual = mutate("genuine_new", dmi_bios=make_mocks.dmi_bios("Dell Inc.", "1.0", "06/01/2018"))
    manual["claimed_year"] = None
    assert status_of(audit.evaluate(raw, manual), "mfgdate") == "warn"


def test_edid_checksum_detects_tampering():
    raw, manual = make_mocks.build("genuine_new")
    h = raw["edid_hex"]["card0-eDP-1"]
    raw["edid_hex"]["card0-eDP-1"] = h[:40] + "ff" + h[42:]           # flip a byte
    assert status_of(audit.evaluate(raw, manual), "display") == "warn"


def test_charger_plugged_but_discharging_is_bad():
    r = run_scenario("repaired_fraud")[0]
    assert status_of(r, "charger") == "bad"
    raw, manual = make_mocks.build("genuine_new")
    manual.update(charger_watt=65, required_watt=65)
    raw["upower"] = raw["upower"].replace("state:                charging", "state:                discharging")
    f = {x["key"]: x for x in audit.evaluate(raw, manual)["findings"]}
    assert f["charger"]["status"] == "bad" and "ڈسچارج" in f["charger"]["detail"]


def test_previous_data_and_crash_dumps():
    f = {x["key"]: x for x in run_scenario("repaired_fraud")[0]["findings"]}
    assert f["prevdata"]["status"] == "warn" and "7" in f["prevdata"]["detail"]
    assert status_of(run_scenario("genuine_new")[0], "prevdata") == "ok"
    raw, manual = mutate("genuine_new", os_profiles=None, os_minidumps=None)
    assert status_of(audit.evaluate(raw, manual), "prevdata") == "na"


def test_security_row():
    assert status_of(run_scenario("genuine_new")[0], "security") == "ok"
    raw, manual = mutate("genuine_new", tpm=False)                     # 2024 BIOS but no TPM
    assert status_of(audit.evaluate(raw, manual), "security") == "warn"
    raw, manual = make_mocks.build("desktop_ok")                       # desktops: no TPM warning
    assert status_of(audit.evaluate(raw, manual), "security") == "ok"


def test_chassis_serial_mismatch():
    raw, manual = mutate("genuine_new", dmi_chassis=make_mocks.chassis("Notebook", "OTHER123"))
    assert status_of(audit.evaluate(raw, manual), "serial") == "warn"


def test_usb_port_results():
    good = {"usb": {"stick_usb3": True, "ports": [{"n": 1, "found": True, "speed": 5000}, {"n": 2, "found": True, "speed": 10000}]}}
    slow = {"usb": {"stick_usb3": True, "ports": [{"n": 1, "found": True, "speed": 480}, {"n": 2, "found": False}]}}
    assert {x["key"]: x["status"] for x in audit.check_hw(good)}["usbports"] == "ok"
    assert {x["key"]: x["status"] for x in audit.check_hw(slow)}["usbports"] == "warn"
    assert {x["key"]: x["status"] for x in audit.check_hw({})}["usbports"] == "na"


def test_fingerprint_and_branding_in_report(tmp_path):
    raw, manual = make_mocks.build("genuine_new")
    d1, d2 = audit.build_report(raw, manual, {}), audit.build_report(raw, manual, {})
    assert d1["raw_sha256"] == d2["raw_sha256"] and len(d1["raw_sha256"]) == 64
    raw["wifi_mbps"] = 1.0
    assert audit.build_report(raw, manual, {})["raw_sha256"] != d1["raw_sha256"]
    md = audit.render_markdown(d1)
    assert "GHAZI & LUQMAN" in md and "غازی اور لقمان" in md and "SHA-256" in md


def test_history_csv_is_appended(tmp_path):
    base = os.path.join(ROOT, "mock_data", "genuine_new")
    hist = tmp_path / "history.csv"
    for i in range(2):
        cmd = [sys.executable, os.path.join(ROOT, "Audit", "audit.py"), "--no-ai", "--out", str(tmp_path / ("m%d" % i)),
               "--mock", os.path.join(base, "raw.json"), "--manual", os.path.join(base, "manual.json"),
               "--history", str(hist)]
        assert subprocess.run(cmd, capture_output=True, env={**os.environ, "AUDIT_TODAY": "2026-12-12"}).returncode == 0
    rows = hist.read_text(encoding="utf-8").strip().splitlines()
    assert len(rows) == 3 and rows[0].startswith("date,mode,") and "7XK3PQ3" in rows[1]
