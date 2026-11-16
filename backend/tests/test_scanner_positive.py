"""The sample plans contain no amber, green or purple pipelines and no warning box.

These tests draw those assets onto a real plan, inside and outside the map, and
prove the scanner sees them only where it should. Run from backend/:
    python -m pytest tests -q

Set SAFEDIG_SAMPLES if the sample documents are not in the default location.
"""
from __future__ import annotations

import os
from pathlib import Path

import pymupdf
import pytest

from app.vision.map_scanner import MapScanner, locate_map
from app.vision.pages import render_page
from app.vision.profile import DEFAULT_SCAN_PROFILE

SAMPLES = Path(os.getenv("SAFEDIG_SAMPLES", "D:/SafeDigDocuments/SafeDigTest"))
PLAN = SAMPLES / "7" / "GAS.pdf"
ALL_SIGNALS = ["gas_lp_red", "gas_ip_green", "gas_hp_amber", "gas_nhp_purple", "gas_private_pink", "gas_golden_triangle", "gas_red_box", "gas_warning_text"]
AMBER, GREEN, PURPLE = (1, 0.667, 0), (0.333, 1, 0), (0.6, 0.1, 0.85)

pytestmark = pytest.mark.skipif(not PLAN.exists(), reason="sample documents not available")


@pytest.fixture()
def plan():
    document = pymupdf.open(PLAN)
    yield document, document[0]
    document.close()


def scan(page) -> set[str]:
    return {e["signal"] for e in MapScanner(DEFAULT_SCAN_PROFILE).scan(page, 1, ALL_SIGNALS, ocr_map=False).evidence}


def map_rect(page) -> pymupdf.Rect:
    dpi = 150
    box, _ = locate_map(page, render_page(page, dpi), dpi / 72)
    scale = 72 / dpi
    return pymupdf.Rect(box.x0 * scale, box.y0 * scale, box.x1 * scale, box.y1 * scale)


def test_untouched_plan_shows_only_low_pressure(plan):
    assert scan(plan[1]) == {"gas_lp_red"}


@pytest.mark.parametrize("colour,signal", [(AMBER, "gas_hp_amber"), (GREEN, "gas_ip_green"), (PURPLE, "gas_nhp_purple")])
def test_coloured_pipeline_inside_map_is_found(plan, colour, signal):
    _, page = plan
    area = map_rect(page)
    page.draw_line((area.x0 + 60, area.y0 + 60), (area.x1 - 60, area.y0 + 120), color=colour, width=1.5)
    assert signal in scan(page)


@pytest.mark.parametrize("colour,signal", [(AMBER, "gas_hp_amber"), (GREEN, "gas_ip_green"), (PURPLE, "gas_nhp_purple")])
def test_same_line_in_legend_panel_is_ignored(plan, colour, signal):
    _, page = plan
    area = map_rect(page)
    page.draw_line((area.x0 + 60, area.y1 + 90), (area.x1 - 60, area.y1 + 90), color=colour, width=1.5)
    assert signal not in scan(page)


def test_dig_site_boundary_is_not_a_purple_pipeline(plan):
    # The real plan already carries a #cd00cd boundary. It must not register.
    assert "gas_nhp_purple" not in scan(plan[1])


def test_pink_area_is_private_gas(plan):
    _, page = plan
    area = map_rect(page)
    page.draw_rect(pymupdf.Rect(area.x0 + 40, area.y0 + 40, area.x0 + 300, area.y0 + 260), color=None, fill=(1, 0.88, 0.9), fill_opacity=1)
    assert "gas_private_pink" in scan(page)


def test_golden_triangle_is_found(plan):
    _, page = plan
    area = map_rect(page)
    x, y = area.x0 + 150, area.y0 + 150
    page.draw_polyline([(x, y + 18), (x + 10, y), (x + 20, y + 18), (x, y + 18)], color=(0.95, 0.75, 0.05), fill=(0.95, 0.75, 0.05), width=0.5, closePath=True)
    assert "gas_golden_triangle" in scan(page)


def test_red_warning_box_in_panel_is_found(plan):
    _, page = plan
    area = map_rect(page)
    page.draw_rect(pymupdf.Rect(area.x1 - 220, area.y1 + 30, area.x1 - 20, area.y1 + 75), color=(1, 0, 0), fill=(1, 0, 0))
    assert "gas_red_box" in scan(page)


def test_print_notice_is_not_a_warning_box(plan):
    assert not {"gas_red_box", "gas_warning_text"} & scan(plan[1])
