import pro


def test_grades():
    assert pro.soak_grade(0, 70) == "ok"
    assert pro.soak_grade(0, 99) == "warn"
    assert pro.soak_grade(2, 70) == "bad"
    assert pro.gpu_result(0, "GL_RENDERER: llvmpipe\nglmark2 Score: 9")[1] == "na"


def test_boot_usb_blocked():
    assert pro.disk_blocked({"type": "disk", "children": [{"label": "Ventoy"}]})
    assert pro.disk_blocked({"type": "disk", "children": [{"mountpoint": "/x"}]})
    assert not pro.disk_blocked({"type": "disk"})


def test_passport_and_dashboard(tmp_path):
    (tmp_path / "report.json").write_text('{"meta": {"serial": "A1"}, "score": 80}')
    assert pro.passport(str(tmp_path))["serial"] == "A1"
    (tmp_path / "history.csv").write_text("date,model\nx,<script>\n")
    assert pro.dashboard(str(tmp_path))
    assert "&lt;script&gt;" in (tmp_path / "dashboard.html").read_text()
