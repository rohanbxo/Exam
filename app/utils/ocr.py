"""Reads text from photos and scanned pages with RapidOCR, on the CPU.

The models ship inside the rapidocr package, so nothing is downloaded at run time.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from statistics import fmean
from threading import Lock
from typing import List, Optional, Tuple

import numpy as np
from PIL import Image, ImageOps

# Larger images take longer without being read any better.
MAX_SIDE = 2400

# Upright pages score about 0.9, even in messy handwriting. Upside-down ones
# score about 0.6.
UPRIGHT_SCORE = 0.8

_engine = None
# One page at a time: a single read already uses every core.
_lock = Lock()


@dataclass
class Line:
    text: str
    left: float
    top: float
    right: float
    bottom: float


def read_image(image: Image.Image) -> str:
    """Text of a page image, turning the page the right way up if needed."""
    image = _prepare(image)
    lines, score, sideways = _read(image)
    if sideways:
        turned = [_read(image.rotate(angle, expand=True)) for angle in (90, 270)]
        lines, score, _ = max(turned, key=lambda result: result[1])
    elif lines and score < UPRIGHT_SCORE:
        flipped = _read(image.rotate(180))
        if flipped[1] > score:
            lines = flipped[0]
    return in_reading_order(lines)


def _prepare(image: Image.Image) -> Image.Image:
    # Phones store photos sideways and note the rotation in the metadata.
    image = ImageOps.exif_transpose(image)
    if image.has_transparency_data:
        image = image.convert("RGBA")
        page = Image.new("RGBA", image.size, "white")
        image = Image.alpha_composite(page, image)
    image = image.convert("RGB")
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    return image


def _usable_cpus() -> int:
    # A container may be given fewer cores than the machine has. Left to itself,
    # onnxruntime starts a thread for every core and slows down a lot.
    if hasattr(os, "sched_getaffinity"):  # Linux only
        return len(os.sched_getaffinity(0))
    return os.cpu_count() or 1


def _read(image: Image.Image) -> Tuple[List[Line], float, bool]:
    """Lines found, their mean confidence, and whether the text runs vertically."""
    global _engine
    with _lock:
        if _engine is None:
            from rapidocr import RapidOCR

            _engine = RapidOCR(
                params={
                    "Global.log_level": "error",
                    "EngineConfig.onnxruntime.intra_op_num_threads": _usable_cpus(),
                }
            )
        # The per-line direction check mistakes a lot of handwriting for
        # upside-down text and flips it, so whole pages are turned instead.
        result = _engine(np.asarray(image)[:, :, ::-1], use_cls=False)
    if not result.txts:
        return [], 0.0, False
    lines = [
        Line(text, *box.min(axis=0).tolist(), *box.max(axis=0).tolist())
        for text, box in zip(result.txts, result.boxes)
    ]
    tall = sum(line.bottom - line.top > line.right - line.left for line in lines)
    return lines, fmean(result.scores), tall > len(lines) / 2


def in_reading_order(lines: List[Line]) -> str:
    """Join lines top to bottom, reading each column of a two-column page in turn."""
    lines = sorted(lines, key=lambda line: line.top)
    gutter = _find_gutter(lines)
    if gutter is None:
        return _join_rows(lines)

    parts: List[str] = []
    left: List[Line] = []
    right: List[Line] = []
    for line in lines:
        if line.right <= gutter:
            left.append(line)
        elif line.left >= gutter:
            right.append(line)
        else:  # A heading across both columns ends the columns above it.
            parts += [_join_rows(left), _join_rows(right), line.text]
            left, right = [], []
    parts += [_join_rows(left), _join_rows(right)]
    return "\n".join(part for part in parts if part)


def _find_gutter(lines: List[Line]) -> Optional[float]:
    """The x position between two columns of text, or None for a single column."""
    if not lines:
        return None
    start = min(line.left for line in lines)
    width = max(line.right for line in lines) - start
    # Short pieces are words, labels or table cells, not lines of a column.
    long = [line for line in lines if line.right - line.left > width * 0.25]
    for x in (start + width * step / 100 for step in range(40, 61)):
        left = sum(line.right <= x for line in long)
        right = sum(line.left >= x for line in long)
        if min(left, right) >= 5 and left + right >= len(long) * 0.85:
            return x
    return None


def _join_rows(lines: List[Line]) -> str:
    """Put pieces of the same written line back together, left to right."""
    rows: List[List[Line]] = []
    for line in lines:
        row = rows[-1] if rows else None
        middle = (line.top + line.bottom) / 2
        if row and middle < row[0].bottom and all(
            line.left >= other.right or line.right <= other.left for other in row
        ):
            row.append(line)
        else:
            rows.append([line])
    return "\n".join(
        " ".join(line.text for line in sorted(row, key=lambda line: line.left)) for row in rows
    )
