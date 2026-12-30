import json
import os

import extras
import vision

RAW = os.path.join(os.path.dirname(__file__), "..", "mock_data", "used_ok", "raw.json")


def test_slow_link():
    t = "Supported link modes: 100baseT/Full 1000baseT/Full\n Supported pause frame use: No\n Speed: 100Mb/s\n Duplex: Full"
    assert extras.parse_ethtool(t)[0] == "warn"
    assert extras.parse_ethtool("")[0] == "na"


def test_ram_margin():
    assert extras.safe_ram_mb(1700) == 0
    assert extras.safe_ram_mb(5000) == 3464


def test_compare():
    raw = json.load(open(RAW))
    assert extras.compare(raw, raw)[0][1] == "ok"
    assert extras.compare(raw, dict(raw, smart="", nvme_smart=""))[0][1] == "warn"


def test_sign_and_tamper(tmp_path):
    (tmp_path / "report.json").write_text("{}")
    assert extras.sign(str(tmp_path), str(tmp_path / "keys"))
    f, pub = str(tmp_path / "report.json"), str(tmp_path / "shop_public.pem")
    assert extras.verify(f, pub)
    (tmp_path / "report.json").write_text('{"score": 100}')
    assert not extras.verify(f, pub)


def test_wrong_serial_not_accepted():
    assert vision.match_serial(["PF3ABC1Z"], "PF3ABC12")[0] is None
    assert vision.match_serial(["PFSABC12"], "PF3ABC12")[0] == "PFSABC12"
