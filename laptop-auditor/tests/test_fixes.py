import datetime

import audit
import batch1
import forecast


def test_usb_stick_does_not_make_nvme_an_hdd():
    assert not audit.is_rotational("sda Cruzer 1 30G 1\nnvme0n1 KBG30 X9 119G 0")
    assert audit.is_rotational("sda ST1000 S 931G 1")
    assert not audit.is_rotational("")


def test_dummy_screen_year_ignored():
    p = {"bios_date": datetime.date(2019, 9, 17), "edid": {"year": 2014}, "battery": {},
         "ssd": {"hours": 3056}, "cpu": {"model": "Intel(R) Core(TM) i5-7Y54"}}
    assert audit.check_mfgdate(p, {})["status"] == "ok"


def test_fanless_cpu():
    assert audit.fanless("Intel(R) Core(TM) i5-7Y54 CPU", 55)
    assert not audit.fanless("Intel(R) Core(TM) i5-7Y54 CPU", 92)
    assert not audit.fanless("Intel(R) Core(TM) i5-8250U", 55)


def test_network_notes_do_not_raise_risk():
    rep = {"score": 90, "verdict": "YES", "findings": []}
    rows = [("Ethernet enp3s0", "warn", ""), ("Network errors", "warn", ""), ("Firmware security (HSI)", "warn", "")]
    assert batch1.risk(rep, {}, rows)[0] == "Low"


def test_forecast():
    assert forecast.ssd_life(5, 3056) == 58064
    assert forecast.battery_cycles_left(86, 250) == 285
    assert forecast.ssd_life(0, 10) is None and forecast.battery_cycles_left(100, 5) is None
    assert any("تار" in q for q in forecast.questions({"rows": [("Network errors", "warn", "")]}))
