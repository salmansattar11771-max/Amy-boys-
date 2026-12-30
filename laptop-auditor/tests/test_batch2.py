import json

import batch2 as b


def test_disks_and_audio():
    text = json.dumps({"blockdevices": [{"name": "sda", "type": "disk", "serial": "1", "model": "A", "tran": "sata"},
                                        {"name": "sdb", "type": "disk", "tran": "usb"}]})
    d = b.parse_disks(text)
    assert [x["name"] for x in d] == ["sda"]
    assert b.disk_changes(d, []) == ["removed A"]
    assert b.audio_row([{"key": "avtest", "status": "warn", "detail": ""}], "desktop")[1] == "na"
    jack = "name='Headphone Jack'\n ; type\n : values=on\nname='Mic Jack'\n ; type\n : values=on\n"
    assert b.plug_present(jack) and not b.plug_present("")


def test_gpu_parsers():
    assert b.vkmark_result(0, "Device Name: llvmpipe\nvkmark Score: 5")[1] == "na"
    assert b.vkmark_result(0, "Device Name: Intel HD\nvkmark Score: 500")[1] == "ok"
    assert b.gpuburn_result("GPU 0(FAULTY)", False)[1] == "bad"
    assert b.gpuburn_result("", True)[1] == "bad"


def test_wipe_proof(tmp_path):
    f = tmp_path / "disk"
    f.write_bytes(bytes(4 << 20))
    assert b.readback(str(f))
    f.write_bytes(bytes(2 << 20) + b"x" + bytes(2 << 20))
    assert not b.readback(str(f))
    pdf = b.certificate({"serial": "S1"}, str(tmp_path))
    assert open(pdf, "rb").read(4) == b"%PDF"
    saved = (tmp_path / "Sanitization_S1.json").read_text()
    assert b.STANDARD in saved and "certified" not in saved.lower()
    assert b.parse_hpa("max sectors = 10/20, HPA is enabled", "Real max sectors: 30") == {"hpa": True, "dco": True}


def test_locks_graph_fleet(tmp_path):
    p = tmp_path / "fw/x/authentication/Admin"
    p.mkdir(parents=True)
    (p / "is_enabled").write_text("1\n")
    assert b.password_row(b.bios_passwords(str(tmp_path / "fw")))[1] == "warn"
    assert b.computrace_row("", "enabled")[1] == "bad"
    (tmp_path / "win/Windows/CCM").mkdir(parents=True)
    assert b.mdm_indicators(str(tmp_path / "win")) == ["SCCM client"]
    run = tmp_path / "r1"
    run.mkdir()
    b.save_soak([(0, 40, 2.0), (5, 80, 1.5)], str(run))
    assert (run / "soak.png").exists()
    (run / "report.json").write_text('{"meta": {"serial": "<x>"}, "extras": {"risk": "Low"}}')
    assert b.fleet(str(tmp_path))[0]["status"] == "Pass"
    assert "<x>" not in (tmp_path / "fleet_dashboard.html").read_text()
    assert not b.sync("file:///etc/passwd", str(run / "report.json"))
