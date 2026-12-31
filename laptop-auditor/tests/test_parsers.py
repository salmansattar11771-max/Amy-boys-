"""Fixtures marked real were captured from the actual tool; the others are hand-written from its format."""
import json
import os
import subprocess
import sys

import pytest

import deep
import offline_db as db
import parsers as p
import pro
import toolbox

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "iso_tools"))
import shredos_brand  # noqa: E402


def fixture(name):
    with open(os.path.join(ROOT, "tests", "fixtures", name), encoding="utf-8") as fh:
        return fh.read()


FWUPD = {"SecurityAttributes": [{"Name": "Secure Boot", "Flags": []}, {"Name": "TPM", "Flags": ["success"]}],
         "HostSecurityId": "HSI:0! (v2.0)"}
SMART = {"critical_warning": 0, "media_errors": 0, "num_err_log_entries": 0, "percent_used": 5}
CTRL = {"mn": "KBG30 ", "sn": "X9", "fr": "1.0"}
TEST_LOG = {"List of Valid Reports": [{"Self test result": 0}, {"Self test result": 7}, {"Self test result": 15}]}
GPU_TOP = '[{"frequency":{"actual":300},"engines":{"Render/3D/0":{"busy":1.5}}},\n{"frequency":{"actual":900},"engines":{"Render/3D/0":{"busy":80}}},'
PTS = "<PhoronixTestSuite><Result><Title>7-Zip</Title><Scale>MIPS</Scale><Data><Entry><Value>9000</Value></Entry></Data></Result></PhoronixTestSuite>"
CHIP = "[+] PASSED: BIOS protected\n[-] FAILED: SPI unlocked\n[!] WARNING: check SMM\n"


@pytest.mark.parametrize("func,good,check", [
    (p.fwupd, json.dumps(FWUPD), lambda d: d["hsi"] == 0 and d["warnings"] and d["failed"] == ["Secure Boot"]),
    (p.edid, fixture("edid_decode_real.txt"), lambda d: (d["pnp"], d["code"], d["year"], d["resolution"], d["name"]) == ("AUO", 0, 2012, "1920x1080", "faytech")),
    (p.stui, '{"Temp": {"Core 0": "71"}, "Frequency": {"Avg": "2600"}}', lambda d: d == {"temp": 71.0, "ghz": 2.6}),
    (p.smart_log, json.dumps(SMART), lambda d: d["percent_used"] == 5),
    (p.error_log, '{"errors": [{"error_count": 2}, {"error_count": 0}]}', lambda d: d == 1),
    (p.id_ctrl, json.dumps(CTRL), lambda d: d["model"] == "KBG30"),
    (p.self_test, json.dumps(TEST_LOG), lambda d: d == {"run": 2, "failed": 1}),
    (p.smartctl_errors, "ATA Error Count: 4", lambda d: d == 4),
    (p.smartctl_selftest, "# 1  Short offline  Completed without error\n# 2  Extended  Completed: read failure", lambda d: d == {"run": 2, "failed": 1}),
    (p.intel_gpu_top, GPU_TOP, lambda d: d == {"samples": 2, "max_busy": 80.0, "max_mhz": 900.0}),
    (p.hwprobe, fixture("hwprobe_real.txt"), lambda d: d["devices"] == 3 and d["failed"] == []),
    (p.lact, "GPU: HD 615\nVBIOS version: 1.2\nnoise", lambda d: d["vbios version"] == "1.2"),
    (p.pts, PTS, lambda d: d == [("7-Zip", 9000.0, "MIPS")]),
    (p.gpu_burn, "Temps: 71 C\nerrors: 0\nGPU 0: OK\nGPU 1: OK", lambda d: d["faulty"] == [] and d["max_temp"] == 71),
    (p.uefi_report, fixture("uefiextract_real.txt"), lambda d: d["volumes"] >= 2 and d["files"] >= 1 and not d["intel_me"]),
    (p.chipsec, CHIP, lambda d: [len(v) for v in d.values()] == [1, 1, 1]),
])
def test_normal_output(func, good, check):
    assert check(func(good))


@pytest.mark.parametrize("func", [p.fwupd, p.edid, p.stui, p.smart_log, p.error_log, p.id_ctrl, p.self_test,
                                  p.smartctl_errors, p.smartctl_selftest, p.intel_gpu_top, p.hwprobe, p.lact,
                                  p.pts, p.gpu_burn, p.uefi_report, p.chipsec])
@pytest.mark.parametrize("bad", ["", "{broken <junk"])
def test_empty_and_malformed(func, bad):
    assert func(bad) is None


@pytest.mark.parametrize("func,text,check", [
    (p.hwprobe, "pci:1;02;failed;network;x;Intel;WiFi;Intel;WiFi", lambda d: d["failed"] == ["WiFi (network)"]),
    (p.gpu_burn, "errors: 12\nGPU 0(FAULTY)\nGPU 1(OK)", lambda d: d["faulty"] == [0] and d["errors"] == 12),
    (p.edid, "Manufacturer: AUO\nModel: 5\nChecksum: 0x10 (should be 0x11)", lambda d: not d["checksum_ok"]),
    (p.uefi_report, " Region | ME | 0 | 1 | 2 | ME region", lambda d: d["intel_me"]),
    (p.smartctl_errors, "No Errors Logged", lambda d: d == 0),
])
def test_fault_output(func, text, check):
    assert check(func(text))


@pytest.mark.parametrize("smart,extra,status", [
    (SMART, {}, "ok"),
    (dict(SMART, percent_used=95), {}, "warn"),
    (dict(SMART, media_errors=3), {}, "bad"),
    (SMART, {"self-test-log": json.dumps(TEST_LOG)}, "bad"),
    (None, {}, "na"),
])
def test_nvme_status(smart, extra, status):
    assert toolbox.nvme_status(dict(extra, **({"smart-log": json.dumps(smart)} if smart else {})))[0] == status


@pytest.mark.parametrize("temps,throttled,status", [([(0, 60, 3.0), (2, 70, 2.9)], 0, "cool"), ([(0, 60, 3.0), (2, 95, 1.2)], 1, "hot")])
def test_thermal_summary(temps, throttled, status):
    assert p.thermal_summary(temps)["throttled_samples"] == throttled
    assert p.thermal_summary([]) is None


@pytest.mark.parametrize("judge,text,status", [
    (toolbox.j_fwupd, json.dumps(FWUPD), "warn"), (toolbox.j_gpu, GPU_TOP, "ok"), (toolbox.j_lact, "GPU: x", "ok"),
    (toolbox.j_chipsec, CHIP, "bad"), (toolbox.j_hwprobe, "a;b;failed;c;d;e;f", "warn")])
def test_rows(tmp_path, monkeypatch, judge, text, status):
    monkeypatch.setattr(pro, "cmd", lambda *a, **k: (0, text))
    assert toolbox.capture(str(tmp_path), "x", ["x"], "x.txt", judge)[1] == status
    monkeypatch.setattr(pro, "cmd", lambda *a, **k: (None, ""))
    assert toolbox.capture(str(tmp_path), "x", ["x"], "x.txt", judge)[1] == "na"


def test_edid_row_uses_database():
    hit = lambda pnp, code: {"inch": "15", "res": "1920x1080"}
    assert "database: 15 inch" in toolbox.j_edid(fixture("edid_decode_real.txt"), hit)[1]
    assert "database me nahi" in toolbox.j_edid(fixture("edid_decode_real.txt"), lambda *a: None)[1]
    assert toolbox.j_edid("junk") is None


@pytest.fixture
def base(tmp_path):
    docs = {"pci": "8086  Intel\n\t591e  HD Graphics 615\n", "intel": '"CpuName","TDP","Total Cores"\n"Intel Core i5-7Y54","4.5 W","2"\n',
            "amd": '"Name"\n', "nvme": "| Model | Days | Err |\n|--|--|--|\n| KBG30ZMT128G | 100 | 0 |\n",
            "ssd": "", "hdd": "", "edid": "| Model | Made | Inch | Res |\n|--|--|--|--|\n| AUO10EC | 2014 | 15.3 | 1366x768 |\n"}
    urls = {v: k for k, v in db.SOURCES.items()}
    path = str(tmp_path / "hw.sqlite")
    db.build(lambda u: docs[urls[u]], path)
    return path


@pytest.mark.parametrize("query,kind", [("HD Graphics", "pci"), ("7Y54", "cpu"), ("KBG30ZMT128G", "smart"),
                                        ("AUO10EC", "edid"), ("Kernel-Power", "note")])
def test_unified_index(base, query, kind):
    assert db.search(query, base)[0].startswith(kind)


@pytest.mark.parametrize("args,found", [(("auo", 0x10EC), True), (("AUO", 1), False), (("XXX", 0x10EC), False)])
def test_lookup_edid(base, args, found):
    assert bool(db.lookup_edid(*args, path=base)) == found


def test_search_fallbacks(base, tmp_path, monkeypatch):
    assert db.search("", base) == [] == db.search("x", str(tmp_path / "none"))
    monkeypatch.setattr(db, "search", lambda q: [])
    assert "Airplane" in deep.search_notes("wifi blocked")[0]


@pytest.mark.parametrize("ram,have,want", [
    (4, ["qwen3:4b"], None), (7.5, ["qwen3:4b", "qwen3:8b"], "qwen3:4b"), (12, ["qwen3:4b", "qwen3:8b"], "qwen3:4b"),
    (16, ["qwen3:4b", "qwen3:8b"], "qwen3:8b"), (16, ["qwen3:4b"], "qwen3:4b"), (7.5, ["qwen2.5:3b"], "qwen2.5:3b")])
def test_ram_tiers(ram, have, want):
    assert deep.pick(ram, have) == want


def test_context_cap():
    assert [deep.context(r) for r in (7.5, 12, 16)] == [4096, 8192, 8192]


@pytest.mark.parametrize("output,want", [("No Errors Logged", {"error": 0}), ("Permission denied", "live read ki ijazat ya data nahi")])
def test_live_smart(output, want):
    calls = []
    assert deep.smart_live("error", lambda a: calls.append(a) or (0, output), "/dev/x") == want
    assert "sudo" not in calls[0]


def test_live_nvme():
    assert deep.nvme_errors_live(lambda a: (0, '{"errors": []}')) == {"error_entries": 0}
    assert isinstance(deep.nvme_errors_live(lambda a: (1, "denied")), str)


@pytest.mark.parametrize("name,ok", [("d.bin", True), ("small.bin", False), ("none", False)])
def test_dump_safety(tmp_path, name, ok):
    (tmp_path / "d.bin").write_bytes(bytes(600_000))
    (tmp_path / "small.bin").write_bytes(b"x")
    assert (toolbox.dump_problem(str(tmp_path / name)) is None) == ok
    assert toolbox.dump_problem("/dev/null")


def test_bench_needs_installed_test(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert "install" in toolbox.bench(str(tmp_path))[2]


@pytest.mark.parametrize("args,code", [([], 1), (["--i-understand-it-can-hang-not"], 1)])
def test_chipsec_setup_gate(args, code):
    assert subprocess.run(["bash", os.path.join(ROOT, "setup_chipsec.sh")] + args, capture_output=True).returncode == code


def test_gpu_burn_build_blocks_without_cuda():
    r = subprocess.run(["bash", os.path.join(ROOT, "build_gpu_burn.sh")], capture_output=True, text=True)
    assert r.returncode == 2 and "BLOCKED" in r.stderr


def fake_wget(tmp_path, body):
    tool = tmp_path / "bin" / "wget"
    tool.parent.mkdir()
    tool.write_text("#!/bin/sh\n" + body)
    tool.chmod(0o755)
    (tmp_path / "usb").mkdir()
    return dict(os.environ, PATH="%s:%s" % (tool.parent, os.environ["PATH"]))


def iso(env, tmp_path, *flags):
    return subprocess.run(["bash", os.path.join(ROOT, "iso_tools", "download_isos.sh"), *flags, str(tmp_path / "usb"), "memtest"],
                          capture_output=True, text=True, env=env)


@pytest.mark.parametrize("sums,expect", [("%s  mt86plus_9.00_x86_64.iso.zip" % ("a" * 64), "[DRY]"), ("junk", "[KAMI]")])
def test_iso_dry_run(tmp_path, sums, expect):
    env = fake_wget(tmp_path, 'echo "%s"\n' % sums)
    assert expect in iso(env, tmp_path, "--dry-run").stdout


def test_iso_corrupt_download_rejected(tmp_path):
    body = 'case "$1" in -qO-) echo "%s  mt86plus_9.00_x86_64.iso.zip";; *) echo bad > "$5";; esac\n' % ("a" * 64)
    out = iso(fake_wget(tmp_path, body), tmp_path).stdout
    assert "KHARAB" in out and os.listdir(tmp_path / "usb" / "ISOs") == []


def test_shredos_config(tmp_path):
    text = shredos_brand.generate('Ali"; x', "R1", date="2026-01-01")
    assert shredos_brand.validate(text) and '"Ali' in text and 'Ali"; x' not in text
    assert not shredos_brand.validate(shredos_brand.generate("")) and not shredos_brand.validate("junk")
    assert shredos_brand.verify_usb(str(tmp_path)) == ["ISOs/shredos*.iso", "nwipe.conf"]
    (tmp_path / "ISOs").mkdir()
    (tmp_path / "ISOs" / "shredos-x.iso").write_bytes(b"")
    (tmp_path / "nwipe.conf").write_text(text)
    assert shredos_brand.verify_usb(str(tmp_path)) == []


@pytest.mark.parametrize("temp,status", [("0", "na"), ("60", "ok")])
def test_thermal_needs_temperature(tmp_path, monkeypatch, temp, status):
    out = '{"Temp": {"c": "%s"}, "Frequency": {"Avg": "2000"}}' % temp
    monkeypatch.setattr(pro, "cmd", lambda *a, **k: (0, out))
    assert toolbox.thermal_timeline(str(tmp_path), count=2, gap=0)[1] == status


@pytest.mark.parametrize("result,status", [((8, ""), "ok"), ((0, "2"), "ok"), ((1, "bad image"), "na"), ((None, ""), "na")])
def test_uefifind_exit_codes(tmp_path, monkeypatch, result, status):
    dump = tmp_path / "d.bin"
    dump.write_bytes(bytes(600_000))
    monkeypatch.setattr(pro, "cmd", lambda args, t=60: result if "uefifind" in args[0] else (1, ""))
    assert [r for r in toolbox.bios_inspect(str(tmp_path), str(dump)) if r[0] == "BIOS UEFIFind"][0][1] == status


@pytest.mark.parametrize("text", ["", "Organisation_Details :\n{\n};\n", 'Organisation_Details :\n{\n  Business_Name = "x";\n};\n'])
def test_shredos_rejects_incomplete(text):
    assert not shredos_brand.validate(text)
