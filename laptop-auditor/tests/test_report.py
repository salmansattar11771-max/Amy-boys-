# -*- coding: utf-8 -*-
import os

import pytest

import audit
import make_mocks
import report_maker

pytestmark = pytest.mark.skipif(report_maker.first_existing(report_maker.URDU_FONTS) is None,
                                reason="no Urdu-capable font installed")


def report_data(name):
    raw, manual = make_mocks.build(name)
    return audit.build_report(raw, manual, {})


def test_pdf_and_qr_created(tmp_path):
    pdf, qr = report_maker.make_pdf(report_data("repaired_fraud"), str(tmp_path))
    assert os.path.basename(pdf) == "Laptop_Report_UNKNOWN_2026-12-12.pdf"
    assert open(pdf, "rb").read(4) == b"%PDF" and os.path.getsize(pdf) > 20000
    assert qr and os.path.getsize(qr) > 500


def test_pdf_name_uses_serial(tmp_path):
    pdf, _ = report_maker.make_pdf(report_data("genuine_new"), str(tmp_path))
    assert os.path.basename(pdf) == "Laptop_Report_7XK3PQ3_2026-12-12.pdf"


def test_photos_are_appended(tmp_path):
    from PIL import Image
    with_dir, without_dir = tmp_path / "with", tmp_path / "without"
    with_dir.mkdir()
    without_dir.mkdir()
    for n in ("Photo_Front.jpg", "Photo_Serial.jpg"):
        Image.new("RGB", (800, 600), (200, 50, 50)).save(with_dir / n)
    data = report_data("genuine_new")
    pdf_with, _ = report_maker.make_pdf(data, str(with_dir))
    pdf_without, _ = report_maker.make_pdf(data, str(without_dir))
    assert os.path.getsize(pdf_with) > os.path.getsize(pdf_without)


def test_qr_payload_is_short_ascii():
    p = report_maker.build_qr_payload(report_data("repaired_fraud"))
    assert len(p.encode()) <= 1000 and p.isascii()
    assert "DO NOT BUY" in p and "Serial:" in p


def test_no_battery_report_builds(tmp_path):
    pdf, _ = report_maker.make_pdf(report_data("desktop_no_battery"), str(tmp_path))
    assert os.path.exists(pdf)


def test_desktop_report_builds(tmp_path):
    pdf, _ = report_maker.make_pdf(report_data("desktop_fraud"), str(tmp_path))
    assert os.path.exists(pdf)
    assert "DESKTOP" in report_maker.build_qr_payload(report_data("desktop_fraud"))
