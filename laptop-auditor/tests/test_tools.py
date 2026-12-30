import json
import os
import subprocess

import deep
import fakecheck
import offline_db as db
import pro
import toolbox

DOCS = {"pci": "8086  Intel Corporation\n\t591e  HD Graphics 615\nC 00  x\n",
        "intel": '"CpuName","TDP","Total Cores"\n"Intel Core i5-7Y54 Processor","4.5 W","2"\n', "amd": '"Name"\n',
        "nvme": "| MFG | Model | Days | Err |\n|---|---|---|---|\n| T | KBG30ZMT128G | 100 | 0 |\n| T | KBG30ZMT128G | 300 | 2 |\n",
        "ssd": "", "hdd": "", "edid": "| Model | Made |\n|---|---|\n| AUO1 | 2014 |\n"}


def make(tmp_path):
    path = str(tmp_path / "hw.sqlite")
    urls = {v: k for k, v in db.SOURCES.items()}
    assert db.build(lambda u: DOCS[urls[u]], path) == []
    return path


def test_database(tmp_path):
    p = make(tmp_path)
    assert db.lookup_pci("8086:591E", p) == "Intel Corporation HD Graphics 615"
    assert db.lookup_cpu("Intel(R) Core(TM) i5-7Y54 CPU @ 1.20GHz", p)["tdp"] == "4.5 W"
    assert db.lookup_smart("KBG30ZMT128G TOSHIBA", p) == {"samples": 2, "avg_power_on_days": 200, "drives_with_errors": 1}
    assert db.lookup_smart("", p) is None and db.lookup_pci("1:1", str(tmp_path / "none")) is None


def test_agent_tools_and_text_fallback():
    assert deep.dmesg_errors("ok\nmce: Hardware Error\n") == ["mce: Hardware Error"]
    assert deep.pick(16, ["qwen3:8b"]) == "qwen3:8b"
    assert deep.pick(2, []) is None
    replies = iter([{"message": {"content": '{"name": "get_smart_errors", "arguments": {}}'}},
                    {"message": {"content": "theek"}}])
    assert deep.ask({"findings": []}, "?", "m", lambda p: next(replies)) == "theek"
    assert {"get_thermal_summary", "lookup_pci_id", "lookup_smart_reliability"} <= set(deep.tools_for({}))


def test_missing_tools_are_na(tmp_path, monkeypatch):
    monkeypatch.setattr(pro, "cmd", lambda *a, **k: (None, ""))
    assert {r[1] for r in toolbox.deep_tools(str(tmp_path))} == {"na"}
    assert toolbox.bench(str(tmp_path))[1] == "na"
    assert toolbox.bios_inspect(str(tmp_path), "/none")[0][1] == "na"
    assert toolbox.chipsec(str(tmp_path), lambda _: "no")[2] == "cancel"
    assert toolbox.media_errors('{"media_errors": 3}') == 3 and toolbox.media_errors("x") == 0


def test_bios_inspect_keeps_original(tmp_path, monkeypatch):
    dump = tmp_path / "d.bin"
    dump.write_bytes(b"abc")
    monkeypatch.setattr(pro, "cmd", lambda args, t=60: (0, "scan of " + args[1]))
    rows = toolbox.bios_inspect(str(tmp_path), str(dump))
    assert [r[1] for r in rows] == ["ok", "ok"] and dump.read_bytes() == b"abc"


def test_fake_guards(tmp_path, monkeypatch):
    assert fakecheck.refuse_mount("/")
    assert fakecheck.refuse_mount(str(tmp_path)) is None
    (tmp_path / "1.h2w").write_text("mine")
    assert fakecheck.refuse_mount(str(tmp_path))
    good = "Data OK: 1 GB (2 sectors)\nData LOST: 0.00 Byte (0 sectors)"
    assert fakecheck.read_result(0, good)[0] == "ok"
    assert fakecheck.read_result(0, good + "\nCorrupted: 1 KB (2 sectors)")[0] == "bad"
    assert fakecheck.read_result(0, "")[0] == "na"
    calls = []
    monkeypatch.setattr(fakecheck.subprocess, "call", lambda a: calls.append(a) or 0)
    for tran, label, answer, ran in (("usb", "", "YES WIPE", 1), ("nvme", "", "YES WIPE", 0),
                                     ("usb", "Ventoy", "YES WIPE", 0), ("usb", "", "yes", 0)):
        info = {"type": "disk", "tran": tran, "label": label}
        monkeypatch.setattr(pro, "cmd", lambda *a, **k: (0, json.dumps({"blockdevices": [info]})))
        calls.clear()
        fakecheck.destructive("/dev/x", lambda _: answer)
        assert len(calls) == ran


def test_iso_script_needs_folder():
    script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "iso_tools", "download_isos.sh")
    assert subprocess.run(["bash", script, "/no/such"], capture_output=True).returncode == 1
