"""PDF and OCR MCP server: page triage, text, OCR, map scanning and image rendering."""
from __future__ import annotations

import base64
import hashlib
import json
import sys
from pathlib import Path

import cv2
import pymupdf
from mcp.server.fastmcp import FastMCP

from app.analysis.fields import plan_header
from app.mcp_servers.runtime import repos, storage_dir
from app.vision.map_scanner import MapScanner, locate_map, triage_page
from app.vision.ocr import join_lines, ocr_image
from app.vision.pages import render_page

server = FastMCP("safedig-pdf")
TRIAGE_VERSION = 1


def _scan_profile() -> dict:
    return repos().settings.get("scan_profile")


def _encode_jpeg(image, quality: int = 80) -> str:
    ok, buffer = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise RuntimeError("Could not encode page image")
    return base64.b64encode(buffer.tobytes()).decode()


def _map_view(path: str, page: int, dpi: int):
    with pymupdf.open(path) as document:
        image = render_page(document[page - 1], dpi)
        region, _ = locate_map(document[page - 1], image, dpi / 72.0)
    return image, region


@server.tool()
def inspect_pdf(path: str) -> dict:
    """Validate that a file is a readable, unencrypted PDF with at least one page."""
    file = Path(path)
    with open(file, "rb") as handle:
        if handle.read(5) != b"%PDF-":
            return {"valid": False, "reason": "File content is not a PDF."}
    try:
        with pymupdf.open(file) as document:
            if document.needs_pass:
                return {"valid": False, "reason": "PDF is password protected."}
            if document.page_count == 0:
                return {"valid": False, "reason": "PDF has no pages."}
            for page in document:
                page.get_pixmap(dpi=10)
            return {"valid": True, "reason": "", "pages": document.page_count}
    except Exception:  # any parser failure means the file is corrupt
        return {"valid": False, "reason": "Corrupted PDF: the file could not be read."}


@server.tool()
def read_text_layer(path: str, max_pages: int = 5) -> dict:
    """Return the embedded text of the first pages without running OCR."""
    with pymupdf.open(path) as document:
        return {"text": "\n".join(document[i].get_text() for i in range(min(max_pages, document.page_count)))}


@server.tool()
def triage_pages(path: str, max_ocr_pages: int = 60, stop_ocr_after_plan: bool = False) -> dict:
    """Classify every page as MAP, LEGEND, CROSS_SECTION, LETTER or OTHER and return its text.

    With stop_ocr_after_plan, image-only pages after a complete plan title block
    are not OCR'd. Water plans use this, because only their title block is needed
    and they often arrive with long guidance booklets attached.

    The result is cached outside the document folders, so OCR runs once per document.
    """
    key = hashlib.sha256(f"{path}|{max_ocr_pages}|{int(stop_ocr_after_plan)}".encode()).hexdigest()
    cache = storage_dir("cache", "triage") / f"{key}.json"
    if cache.exists():
        stored = json.loads(cache.read_text(encoding="utf-8"))
        if stored.get("version") == TRIAGE_VERSION:
            return stored
    pages, ocr_used, plan_found = [], 0, False
    with pymupdf.open(path) as document:
        for page in document:
            result = triage_page(page, allow_ocr=ocr_used < max_ocr_pages and not plan_found)
            ocr_used += result["text_source"] == "ocr"
            pages.append(result)
            if stop_ocr_after_plan and result["kind"] == "MAP":
                header = plan_header(result["text"])
                plan_found = bool(header["date_requested"] and header["scheme_ref"])
    payload = {"version": TRIAGE_VERSION, "pages": pages, "ocr_pages": ocr_used}
    cache.write_text(json.dumps(payload), encoding="utf-8")
    return payload


@server.tool()
def page_words(path: str, page: int) -> dict:
    """Return the words on a 1-based page with coordinates [x0, y0, x1, y1, text]."""
    with pymupdf.open(path) as document:
        return {"words": [[round(w[0], 1), round(w[1], 1), round(w[2], 1), round(w[3], 1), w[4]] for w in document[page - 1].get_text("words")]}


@server.tool()
def scan_map_page(path: str, page: int, signals: list[str], ocr_map: bool = False) -> dict:
    """Run the colour, area, symbol and text detectors on the map region of a page."""
    with pymupdf.open(path) as document:
        return MapScanner(_scan_profile()).scan(document[page - 1], page, signals, ocr_map).__dict__


@server.tool()
def render_map_image(path: str, page: int, dpi: int = 130) -> dict:
    """Render the map area of a page as a base64 JPEG, without legend or title block."""
    image, region = _map_view(path, page, dpi)
    return {"image_base64": _encode_jpeg(image[region.y0: region.y1, region.x0: region.x1]), "page": page}


@server.tool()
def render_full_page_image(path: str, page: int, dpi: int = 100) -> dict:
    """Render a whole page as a base64 JPEG, including the panel below the map."""
    with pymupdf.open(path) as document:
        return {"image_base64": _encode_jpeg(render_page(document[page - 1], dpi)), "page": page}


@server.tool()
def ocr_page_panel(path: str, page: int, dpi: int = 170) -> dict:
    """Read the legend and title panel of a plan, where logos and legal notes sit."""
    image, region = _map_view(path, page, dpi)
    return {"text": join_lines(ocr_image(image[region.y1:]))}


@server.tool()
def zoom_map_region(path: str, page: int, x0: float, y0: float, x1: float, y1: float, dpi: int = 300) -> dict:
    """Render part of the map area at high zoom. x0-y1 are 0-1 fractions of the map image."""
    image, region = _map_view(path, page, dpi)
    crop = image[region.y0: region.y1, region.x0: region.x1]
    height, width = crop.shape[:2]
    return {"image_base64": _encode_jpeg(crop[int(y0 * height): int(y1 * height), int(x0 * width): int(x1 * width)], 88), "page": page}


@server.tool()
def ocr_map_region(path: str, page: int, x0: float, y0: float, x1: float, y1: float, dpi: int = 220) -> dict:
    """Read text from part of the map area. x0-y1 are 0-1 fractions of the map image."""
    image, region = _map_view(path, page, dpi)
    crop = image[region.y0: region.y1, region.x0: region.x1]
    height, width = crop.shape[:2]
    return {"text": join_lines(ocr_image(crop[int(y0 * height): int(y1 * height), int(x0 * width): int(x1 * width)]))}


if __name__ == "__main__":
    # Tools write protocol frames to stdout, so stray prints must not.
    sys.stdout.reconfigure(encoding="utf-8")
    server.run()
