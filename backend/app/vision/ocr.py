"""Offline OCR built on RapidOCR (ONNX). No system binary or cloud call is needed."""
from __future__ import annotations

import os
import threading
from dataclasses import dataclass

import numpy as np

from app.core.config import get_settings

_engine = None
_lock = threading.Lock()


@dataclass(frozen=True)
class OcrLine:
    text: str
    score: float
    x0: int
    y0: int
    x1: int
    y1: int


def _get_engine():
    global _engine
    with _lock:
        if _engine is None:
            from rapidocr_onnxruntime import RapidOCR

            # Each pipeline worker has its own OCR process, so they share the CPU cores.
            threads = max(1, (os.cpu_count() or 1) // get_settings().worker_concurrency)
            _engine = RapidOCR(intra_op_num_threads=threads, inter_op_num_threads=1)
        return _engine


def ocr_image(image: np.ndarray, min_score: float = 0.5) -> list[OcrLine]:
    """Return text lines sorted top-to-bottom, left-to-right."""
    result, _ = _get_engine()(image)
    lines: list[OcrLine] = []
    for quad, text, score in result or []:
        if float(score) < min_score:
            continue
        xs = [p[0] for p in quad]
        ys = [p[1] for p in quad]
        lines.append(OcrLine(text, float(score), int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys))))
    lines.sort(key=lambda l: (l.y0 // 12, l.x0))
    return lines


def join_lines(lines: list[OcrLine]) -> str:
    return "\n".join(l.text for l in lines)
