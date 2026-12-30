import datetime

import card
import fonts
import reinstall
import winforensics as w

TODAY = datetime.date(2026, 12, 30)


def test_reinstall():
    fresh = {"installed": "2026-12-20", "old": None}
    assert reinstall.row(fresh, 5000, TODAY)[1] == "warn"
    assert reinstall.row(fresh, 10, TODAY)[1] == "na"
    assert reinstall.row({"installed": "2025-01-01", "old": None}, 5000, TODAY)[1] == "ok"
    assert reinstall.row(None, 5000, TODAY)[1] == "na"
    old = dict(w.summarise([]), hw_fatal=2)
    assert reinstall.row(dict(fresh, old=old), 0, TODAY)[1] == "bad"


def test_inspect_missing(tmp_path):
    assert reinstall.inspect(str(tmp_path)) == {"installed": None, "old": None}


def test_font_choice(tmp_path):
    assert fonts.pick(str(tmp_path), str(tmp_path / "none-%s")) is None
    for n in ("Jameel Noori Nastaleeq.ttf", "Jameel Noori Nastaleeq Kasheeda.ttf"):
        (tmp_path / n).write_bytes(b"x")
    regular, heading, name = fonts.pick(str(tmp_path))
    assert "Kash" not in regular and "Kasheeda" in heading and name.startswith("Jameel")


def test_tiles_without_data():
    assert [v for _, v in card.tiles({})] == ["معلوم نہیں"] * 4
