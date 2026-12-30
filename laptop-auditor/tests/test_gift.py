import json
import os
from types import SimpleNamespace

import pytest

import batch2
import firmware
import more
import pro
import ventoy_memtest
import winforensics as w


def ev(provider, eid, day="2026-01-02"):
    return '<Provider Name="%s"></Provider><EventID Qualifiers="">%d</EventID><TimeCreated SystemTime="%s 10:00">' % (provider, eid, day)


def test_black_box():
    s = w.summarise([ev("Microsoft-Windows-WHEA-Logger", 18), ev("disk", 7), ev("Other", 41), "<junk", ""])
    assert (s["hw_fatal"], s["disk_error"], s["power_loss"]) == (1, 1, 0)
    assert w.row(s)[1] == "bad"
    assert w.row(w.summarise([]))[1] == "ok"
    assert w.row(w.summarise([], complete=False))[1] == "na"
    assert w.row(None)[1] == "na"
    assert w.worse(w.summarise([]), s)


@pytest.mark.parametrize("data,status", [
    ({("Select", "Current"): 1, ("ControlSet001\\Services\\Tcpip\\Parameters", "Domain"): "corp.local"}, "warn"),
    ({("ControlSet001\\Control\\CloudDomainJoin\\JoinInfo", None): "yes"}, "warn"),
    ({("ControlSet001\\Services\\Tcpip\\Parameters", "Domain"): ""}, "ok")])
def test_domain(data, status):
    assert w.domain_row(w.domain_info(lambda k, v: data.get((k, v))))[1] == status


def test_domain_unreadable_or_corrupt(tmp_path):
    assert w.domain_row(None)[1] == "na"
    bad = tmp_path / "SYSTEM"
    bad.write_bytes(b"junk")
    for path in (bad, tmp_path / "absent"):
        with pytest.raises(Exception):
            w.read_hive(str(path))
    with pytest.raises(Exception):
        w.parse_log(str(bad))


def test_computrace_and_slots(tmp_path):
    assert firmware.computrace_auto(str(tmp_path)) is None
    d = tmp_path / "dell/attributes/Absolute"
    d.mkdir(parents=True)
    for text, want in (("Enabled\n", "enabled"), ("PermanentlyDisable", "disabled-permanent"), ("Disabled", "disabled"), ("", None)):
        (d / "current_value").write_text(text)
        assert firmware.computrace_auto(str(tmp_path)) == want
    assert firmware.slot_row("")[1] == "na"
    assert "In Use" in firmware.slot_row("System Slot Information\n Designation: S1\n Type: x16\n Current Usage: In Use\n")[2]
    assert firmware.parse_slots("System Slot Information\n")[0]["Type"] == "?"


def test_truncated_outputs():
    assert batch2.parse_disks("{bad") == [] == batch2.parse_disks("")
    assert batch2.parse_hpa("", "") == {"hpa": None, "dco": None}
    assert batch2.vkmark_result(None, "")[1] == "na"
    assert batch2.gpuburn_result("GPU 0", False)[1] == "na"


def test_ventoy(tmp_path):
    iso = tmp_path / "mt.iso"
    iso.write_bytes(b"x")
    usb = tmp_path / "usb"
    (usb / "ventoy").mkdir(parents=True)
    (usb / "ventoy/ventoy.json").write_text('{"control": [1]}')
    ventoy_memtest.install(str(iso), str(usb))
    cfg = json.loads(open(ventoy_memtest.install(str(iso), str(usb))).read())
    assert cfg["control"] == [1] and len(cfg["menu_alias"]) == 1
    (usb / "ventoy/ventoy.json").write_text("{broken")
    with pytest.raises(ValueError):
        ventoy_memtest.install(str(iso), str(usb))
    with pytest.raises(ValueError):
        ventoy_memtest.install(str(iso), str(tmp_path / "none"))


@pytest.mark.parametrize("label,answers,wiped", [
    ("", ["S1", "ERASE"], True), ("Ventoy", ["S1", "ERASE"], False), ("", ["WRONG"], False), ("", ["S1", "no"], False)])
def test_erase_flow(monkeypatch, tmp_path, label, answers, wiped):
    disk = tmp_path / "nvme_mock"
    disk.write_bytes(bytes(2 << 20))
    info = {"path": str(disk), "type": "disk", "serial": "S1", "label": label}
    calls, replies = [], iter(answers)

    def fake_cmd(args, timeout=60):
        if args[0] == "lsblk":
            return 0, json.dumps({"blockdevices": [info]})
        return 0, "max sectors = 10/10"

    monkeypatch.setattr(pro, "cmd", fake_cmd)
    monkeypatch.setattr(more.os, "geteuid", lambda: 0)
    monkeypatch.setattr(more.shutil, "which", lambda x: x)
    monkeypatch.setattr(more, "subprocess", SimpleNamespace(call=lambda a: calls.append(a) or 0))
    monkeypatch.setattr("builtins.input", lambda _: next(replies))
    more.erase(str(disk), str(tmp_path))
    assert bool(calls) == wiped
    cert = tmp_path / "Sanitization_S1.json"
    assert cert.exists() == wiped and (tmp_path / "Sanitization_S1.pdf").exists() == wiped
    if wiped:
        data = json.loads(cert.read_text())
        assert data["standard"] == batch2.STANDARD and data["readback_sample_zero"] is True


def test_erase_needs_root(monkeypatch):
    monkeypatch.setattr(more.os, "geteuid", lambda: 1000)
    assert more.erase("/dev/null") == 1
