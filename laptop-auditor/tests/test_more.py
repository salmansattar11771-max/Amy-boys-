import more


def test_net():
    assert more.net_errors("rx_crc_errors: 500")[1] == "warn"
    assert more.net_errors("rx_packets: 9")[1] == "ok"


def test_fraud():
    assert "BUY" in more.fraud([], {"score": 95})[1][2]
    assert "AVOID" in more.fraud([("RAM", "bad", "")], {"score": 95})[1][2]
    assert "NEGOTIATE" in more.fraud([], {"score": None})[1][2]


def test_erase_guard():
    disk = {"type": "disk", "serial": "S1", "path": "/dev/nvme0n1"}
    assert more.erase_plan(disk)[0] == "nvme"
    assert more.erase_plan(dict(disk, children=[{"label": "Ventoy"}])) is None
    assert more.erase_plan(dict(disk, serial=None)) is None
    assert more.erase_plan(dict(disk, path="/dev/sda", rota=True))[0] == "nwipe"
