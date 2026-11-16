"""Page access helpers shared by triage, OCR and map scanning."""
from __future__ import annotations

import re
from dataclasses import dataclass

import cv2
import numpy as np
import pymupdf as fitz


@dataclass(frozen=True)
class Box:
    """Rectangle in rendered-image pixels."""

    x0: int
    y0: int
    x1: int
    y1: int

    @property
    def width(self) -> int:
        return self.x1 - self.x0

    @property
    def height(self) -> int:
        return self.y1 - self.y0

    @property
    def area(self) -> int:
        return max(self.width, 0) * max(self.height, 0)


def render_page(page: fitz.Page, dpi: int) -> np.ndarray:
    """Render a page to a BGR array, honouring the page's /Rotate flag."""
    pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csRGB, alpha=False)
    rgb = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w, 3)
    return rgb[:, :, ::-1].copy()


def hsv_mask(hsv: np.ndarray, ranges: list) -> np.ndarray:
    """Union of inclusive HSV ranges as a 0/255 mask."""
    mask = np.zeros(hsv.shape[:2], np.uint8)
    for low, high in ranges:
        mask |= cv2.inRange(hsv, np.array(low, np.uint8), np.array(high, np.uint8))
    return mask


def text_spans(page: fitz.Page, scale: float) -> list[tuple[str, Box]]:
    """Text-layer spans with boxes in the rendered (rotated) image frame."""
    spans: list[tuple[str, Box]] = []
    matrix = page.rotation_matrix * fitz.Matrix(scale, scale)
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                if not span["text"].strip():
                    continue
                r = fitz.Rect(span["bbox"]) * matrix
                r.normalize()
                spans.append((span["text"], Box(int(r.x0), int(r.y0), int(r.x1) + 1, int(r.y1) + 1)))
    return spans


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()
