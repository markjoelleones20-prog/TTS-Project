"""
Extract per-page text (including Fish Audio tags like <|speaker:0|>,
[excited], (break)) from a PDF, ready to hand to the TTS generator.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import pdfplumber


@dataclass
class PageText:
    page_number: int  # 1-indexed
    text: str


def extract_pages(pdf_path: str) -> list[PageText]:
    """
    Extract text from every page of a PDF, preserving inline tags exactly
    as written (e.g. <|speaker:0|>, [excited], (break)).

    Blank / whitespace-only pages are skipped.
    """
    pages: list[PageText] = []
    with pdfplumber.open(pdf_path) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            raw = page.extract_text() or ""
            cleaned = _clean_text(raw)
            if cleaned.strip():
                pages.append(PageText(page_number=i, text=cleaned))
    return pages


def _clean_text(text: str) -> str:
    """
    Normalize whitespace introduced by PDF line-wrapping without touching
    the tag syntax itself. PDF extraction often hyphenates or breaks lines
    mid-sentence -- we join lines with a single space so tags don't get
    split across a line break.
    """
    # Join hyphenated line breaks: "exam-\nple" -> "example"
    text = re.sub(r"-\n(?=\w)", "", text)
    # Collapse remaining newlines to spaces (keep paragraph breaks as a
    # single space too, since Fish Audio tags are inline, not line-based)
    text = re.sub(r"\s*\n\s*", " ", text)
    # Collapse repeated whitespace
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def detect_speaker_indices(text: str) -> set[int]:
    """Return the set of speaker indices referenced via <|speaker:N|> in text."""
    return {int(m) for m in re.findall(r"<\|speaker:(\d+)\|>", text)}
