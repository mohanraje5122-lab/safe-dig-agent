"""Reads the order number (Scheme/Reference) printed inside a PDF.

It uses the same parsers as the PDF Analyst, so a number found here is the one the
pipeline would find later. The document type is not known yet at this point (the
Classifier decides it), so every reading is tried:
1. the LSBUD layout on the first page,
2. the plan title block in the text layer of every page (cheap, no OCR),
3. OCR of the first scanned pages, only when nothing was found above.
"""
from __future__ import annotations

import re
from typing import Protocol

import pymupdf

from app.analysis.fields import lsbud_fields, plan_header

OCR_PAGES = 3   # scanned pages read with OCR at most, to keep the upload quick
# An order number holds at least one digit, so a word such as "of" after the label is never taken for one.
_ORDER_LIKE = re.compile(r"(?=[A-Za-z0-9-]*\d)[A-Za-z0-9-]{4,30}")
OCR_DPI = 130   # the same resolution page triage uses


class OrderNumberReader(Protocol):
    def read(self, path: str) -> str | None: ...


def order_like(value: str | None) -> str | None:
    """The first word of a label's value, only when it looks like an order number."""
    token = (value or "").split()[0] if (value or "").split() else ""
    token = token.strip(".,;:()")
    return token if _ORDER_LIKE.fullmatch(token) else None


def normalise_order_no(value: str | None) -> str:
    """Compare order numbers without case or stray spaces."""
    return re.sub(r"\s+", "", value or "").upper()


class PdfOrderNumberReader:
    def read(self, path: str) -> str | None:
        with pymupdf.open(path) as document:
            words = [[*w[:4], w[4]] for w in document[0].get_text("words")]
            found = order_like(lsbud_fields(words)["scheme_ref"]) if words else None
            if found:
                return found
            scanned = []
            for page in document:
                text = page.get_text()
                if text.strip():
                    found = order_like(plan_header(text)["scheme_ref"])
                    if found:
                        return found
                else:
                    scanned.append(page.number)
            return self._read_scanned(document, scanned[:OCR_PAGES])

    @staticmethod
    def _read_scanned(document: pymupdf.Document, page_numbers: list[int]) -> str | None:
        if not page_numbers:
            return None
        from app.vision.ocr import join_lines, ocr_image  # loads the OCR engine only for scanned files
        from app.vision.pages import render_page

        for number in page_numbers:
            found = order_like(plan_header(join_lines(ocr_image(render_page(document[number], OCR_DPI))))["scheme_ref"])
            if found:
                return found
        return None
