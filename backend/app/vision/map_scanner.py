"""Deterministic scanners for utility plans.

Three responsibilities, each small and independently testable:

* :func:`find_map_region` isolates the map from the legend and title block.
* :class:`MapScanner` measures colour lines, shaded areas, symbols and warning boxes.
* :func:`triage_page` decides whether a page is a map at all.

Only the map region is scanned for assets. Legends, letters and guidance are
never counted, which is what stops a legend swatch answering "Yes".
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

import cv2
import numpy as np
import pymupdf as fitz

from app.vision.ocr import join_lines, ocr_image
from app.vision.pages import Box, hsv_mask, normalise, render_page, text_spans

POINTS_PER_INCH = 72.0

_PLAN_MARKERS = (
    "date requested", "job reference", "scheme/reference", "when plotted", "dig sites",
    "powered by digdat", "map centre", "site location",
)
_LEGEND_MARKERS = ("map symbols", "valve open", "syphon", "governor", "cathodic", "end closure")
_PRINT_NOTICE = re.compile(r"pdf designed for a4", re.I)
_CROSS_SECTION = re.compile(r"cross\s*section", re.I)
_DISCLAIMER_WARNING = re.compile(r"warning:?\s*pdf designed for a4", re.I)
_VOLTAGE = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d)?)\s*k\s*v\b", re.I)


def locate_map(page: fitz.Page, image: np.ndarray, px_per_pt: float) -> tuple[Box, bool]:
    """Find the map on a rendered page, using the plan's print notice when it has one."""
    anchors = [box.y1 for text, box in text_spans(page, px_per_pt) if _PRINT_NOTICE.search(text)]
    return find_map_region(image, max(anchors) if anchors else None)


def find_map_region(image: np.ndarray, anchor_y: int | None = None) -> tuple[Box, bool]:
    """Locate the map rectangle on a plan page.

    Plans draw a frame around the map with the legend panel below it. Most print
    "PDF designed for A4" on the map's bottom edge, so the frame line just below
    that text is exact (``anchor_y``). Otherwise, among long horizontal lines in
    the lower part of the page, the bottom edge is the one with the emptiest band
    beneath it: grid lines inside a map have map ink on both sides.

    Returns the region and whether a frame was actually found.
    """
    height, width = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    dark = (gray < 120).astype(np.uint8) * 255
    horizontal = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (int(width * 0.6), 1)))
    rows = np.where((horizontal > 0).sum(axis=1) >= width * 0.6)[0]
    inset = max(6, int(min(height, width) * 0.012))
    if rows.size == 0:
        return Box(inset, inset, width - inset, height - inset), False

    groups: list[int] = []
    for row in rows.tolist():
        if not groups or row - groups[-1] > 3:
            groups.append(row)
    candidates = [r for r in groups if height * 0.55 <= r <= height * 0.92]
    band = max(6, int(height * 0.012))
    ink = (gray < 200)

    def ink_below(row: int) -> float:
        return float(ink[row + 4: row + 4 + band].mean())

    top_rows = [r for r in groups if r < height * 0.12]
    top = (top_rows[0] + 3) if top_rows else inset
    if not candidates:
        return Box(inset, top, width - inset, height - inset), False
    below_anchor = [r for r in candidates if anchor_y is not None and r >= anchor_y - 3]
    bottom = below_anchor[0] if below_anchor else min(candidates, key=lambda r: (round(ink_below(r), 2), r))
    span = np.where(horizontal[bottom - 2: bottom + 3].max(axis=0) > 0)[0]
    left, right = (int(span.min()) + 3, int(span.max()) - 3) if span.size else (inset, width - inset)
    return Box(left, top, right, bottom - 2), True


@dataclass
class Evidence:
    signal: str
    page: int
    length_pt: float = 0.0
    area_ratio: float = 0.0
    count: int = 0
    # Normalised 0-1 box on the page so the UI can highlight it at any zoom.
    bbox: list[float] = field(default_factory=list)
    detail: str = ""


@dataclass
class PageScan:
    page: int
    kind: str
    map_frame_found: bool
    map_box: list[float]
    evidence: list[dict]
    ink_ratio: float
    text_sample: str = ""


class MapScanner:
    """Runs every configured detector against one plan page."""

    def __init__(self, profile: dict):
        self.profile = profile
        self.dpi = int(profile.get("render_dpi", 150))
        self.px_per_pt = self.dpi / POINTS_PER_INCH

    def scan(self, page: fitz.Page, page_no: int, signals: list[str], ocr_map: bool) -> PageScan:
        image = render_page(page, self.dpi)
        region, framed = locate_map(page, image, self.px_per_pt)
        height, width = image.shape[:2]
        spans = text_spans(page, self.px_per_pt)

        full_hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        crop_hsv = full_hsv[region.y0: region.y1, region.x0: region.x1]
        exclusion = self._exclusion_mask(crop_hsv, spans, region)
        evidence: list[Evidence] = []

        for name in signals:
            config = self.profile["lines"].get(name)
            if config:
                evidence += self._scan_line(name, config, crop_hsv, exclusion, region, page_no, width, height)
            config = self.profile["areas"].get(name)
            if config:
                evidence += self._scan_area(name, config, crop_hsv, region, page_no, width, height)
            config = self.profile["symbols"].get(name)
            if config:
                evidence += self._scan_symbol(name, config, crop_hsv, exclusion, region, page_no, width, height)

        if "gas_red_box" in signals:
            evidence += self._scan_red_box(full_hsv, page_no, width, height)

        crop_gray = cv2.cvtColor(image[region.y0: region.y1, region.x0: region.x1], cv2.COLOR_BGR2GRAY)
        ink_ratio = float((crop_gray < 225).mean())

        map_text = self._map_text(image, region, spans, ocr_map)
        evidence += self._scan_text(signals, map_text, page_no)

        return PageScan(
            page=page_no,
            kind="MAP",
            map_frame_found=framed,
            map_box=self._normal(region, width, height),
            evidence=[asdict(e) for e in evidence],
            ink_ratio=round(ink_ratio, 4),
            text_sample=map_text[:400],
        )

    # ------------------------------------------------------------------ masks
    def _exclusion_mask(self, crop_hsv: np.ndarray, spans: list[tuple[str, Box]], region: Box) -> np.ndarray:
        """Pixels no line or symbol detector may use: dig site boundary and map text."""
        mask = hsv_mask(crop_hsv, self.profile["dig_site_hsv"])
        mask = cv2.dilate(mask, np.ones((3, 3), np.uint8))
        for _, box in spans:
            x0, y0 = max(box.x0 - region.x0, 0), max(box.y0 - region.y0, 0)
            x1, y1 = box.x1 - region.x0, box.y1 - region.y0
            if x1 > 0 and y1 > 0:
                mask[y0:y1, x0:x1] = 255
        return mask

    @staticmethod
    def _normal(box: Box, width: int, height: int) -> list[float]:
        return [round(box.x0 / width, 4), round(box.y0 / height, 4), round(box.x1 / width, 4), round(box.y1 / height, 4)]

    # -------------------------------------------------------------- detectors
    def _scan_line(self, name, config, crop_hsv, exclusion, region, page_no, width, height) -> list[Evidence]:
        mask = hsv_mask(crop_hsv, config["hsv"])
        mask[exclusion > 0] = 0
        segment_px = int(config["min_segment_pt"] * self.px_per_pt)
        lines = cv2.HoughLinesP(
            mask, 1, np.pi / 180, threshold=max(15, segment_px // 2),
            minLineLength=segment_px, maxLineGap=int(config["max_gap_pt"] * self.px_per_pt),
        )
        if lines is None:
            return []
        segments = lines.reshape(-1, 4)
        # Hough reports overlapping segments for thick strokes, so measure the
        # area those segments cover and divide by the drawn width.
        drawn_width = 5
        canvas = np.zeros(mask.shape, np.uint8)
        for x0, y0, x1, y1 in segments.tolist():
            cv2.line(canvas, (x0, y0), (x1, y1), 255, drawn_width)
        total_pt = (np.count_nonzero(canvas) / drawn_width) / self.px_per_pt
        if total_pt < config["min_total_pt"]:
            return []
        xs = np.concatenate([segments[:, 0], segments[:, 2]]) + region.x0
        ys = np.concatenate([segments[:, 1], segments[:, 3]]) + region.y0
        box = Box(int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))
        return [Evidence(name, page_no, length_pt=round(total_pt, 1), count=len(segments), bbox=self._normal(box, width, height))]

    def _scan_area(self, name, config, crop_hsv, region, page_no, width, height) -> list[Evidence]:
        """Measure solid shading. Opening removes lines and the grey fringes of text."""
        kernel = int(config.get("open_px", 3))
        mask = cv2.morphologyEx(hsv_mask(crop_hsv, config["hsv"]), cv2.MORPH_OPEN, np.ones((kernel, kernel), np.uint8))
        ratio = np.count_nonzero(mask) / float(mask.size)
        if ratio < config["min_area_ratio"]:
            return []
        ys, xs = np.nonzero(mask)
        box = Box(int(xs.min()) + region.x0, int(ys.min()) + region.y0, int(xs.max()) + region.x0, int(ys.max()) + region.y0)
        return [Evidence(name, page_no, area_ratio=round(ratio, 4), bbox=self._normal(box, width, height))]

    def _scan_symbol(self, name, config, crop_hsv, exclusion, region, page_no, width, height) -> list[Evidence]:
        mask = hsv_mask(crop_hsv, config["hsv"])
        mask[exclusion > 0] = 0
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        px2 = self.px_per_pt ** 2
        found: list[Box] = []
        for contour in contours:
            area = cv2.contourArea(contour)
            if not config["min_area_pt2"] * px2 <= area <= config["max_area_pt2"] * px2:
                continue
            corners = cv2.approxPolyDP(contour, 0.09 * cv2.arcLength(contour, True), True)
            if len(corners) != 3:
                continue
            x, y, w, h = cv2.boundingRect(contour)
            found.append(Box(x + region.x0, y + region.y0, x + w + region.x0, y + h + region.y0))
        if not found:
            return []
        return [Evidence(name, page_no, count=len(found), bbox=self._normal(found[0], width, height))]

    def _scan_red_box(self, full_hsv, page_no, width, height) -> list[Evidence]:
        """A warning box may sit in the map or the plan's panel, so this scans the page."""
        config = self.profile["red_box"]
        mask = hsv_mask(full_hsv, config["hsv"])
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        found: list[Evidence] = []
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            if w < config["min_width_pt"] * self.px_per_pt or h < config["min_height_pt"] * self.px_per_pt:
                continue
            if cv2.contourArea(contour) / float(w * h) < config["min_fill"]:
                continue
            found.append(Evidence("gas_red_box", page_no, count=1, bbox=self._normal(Box(x, y, x + w, y + h), width, height)))
        return found[:1]

    def _map_text(self, image, region, spans, ocr_map) -> str:
        layer = " ".join(
            text for text, box in spans
            if box.y0 >= region.y0 and box.y1 <= region.y1 + 4 and not _DISCLAIMER_WARNING.search(text)
        )
        if not ocr_map:
            return normalise(layer)
        lines = ocr_image(image[region.y0: region.y1, region.x0: region.x1])
        return normalise(layer + " " + join_lines(lines))

    def _scan_text(self, signals, text, page_no) -> list[Evidence]:
        evidence: list[Evidence] = []
        text = _DISCLAIMER_WARNING.sub(" ", text)
        if "elec_hv_label" in signals:
            threshold = float(self.profile.get("hv_threshold_kv", 11))
            high = sorted({float(v) for v in _VOLTAGE.findall(text) if float(v) > threshold})
            if high:
                evidence.append(Evidence("elec_hv_label", page_no, count=len(high), detail=", ".join(f"{v:g}kV" for v in high)))
        groups = {
            "elec_embedded_text": "private_electric_text",
            "gas_private_owner_text": "private_gas_owner_text",
            "gas_warning_text": "gas_warning_text",
        }
        for signal, key in groups.items():
            if signal in signals:
                hits = [w for w in self.profile.get(key, []) if re.search(rf"\b{re.escape(w)}", text)]
                if hits:
                    evidence.append(Evidence(signal, page_no, count=len(hits), detail=", ".join(hits)))
        return evidence


def triage_page(page: fitz.Page, allow_ocr: bool = True, ocr_dpi: int = 130) -> dict:
    """Classify a page as MAP, LEGEND, CROSS_SECTION, LETTER or OTHER.

    Returns the page text as well, so later stages never OCR a page twice.
    """
    text = page.get_text()
    source = "text"
    if len(text.strip()) < 40 and allow_ocr and not _CROSS_SECTION.search(text):
        image = render_page(page, ocr_dpi)
        # Cross-section sheets repeat a long footer. Their title alone settles the type.
        title = join_lines(ocr_image(image[: int(image.shape[0] * 0.12)]))
        body = title if _CROSS_SECTION.search(title) else join_lines(ocr_image(image))
        text = (text + "\n" + body).strip()
        source = "ocr"
    norm = normalise(text)
    plan_hits = sum(marker in norm for marker in _PLAN_MARKERS)
    legend_hits = sum(marker in norm for marker in _LEGEND_MARKERS)
    words = len(norm.split())

    if _CROSS_SECTION.search(norm[:120]) and "date requested" not in norm:
        kind = "CROSS_SECTION"
    elif legend_hits >= 3 and plan_hits == 0:
        kind = "LEGEND"
    elif plan_hits >= 1:
        kind = "MAP"
    elif words >= 60:
        kind = "LETTER"
    else:
        kind = "OTHER"
    return {"page": page.number + 1, "kind": kind, "text": text, "text_source": source, "words": words}
