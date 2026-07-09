"""
Split long page text into API-friendly chunks without breaking mid-word
and without losing track of which speaker is talking across a chunk
boundary (since Fish Audio tags stay in effect until the next tag).
"""

from __future__ import annotations

import re

_SPEAKER_TAG_RE = re.compile(r"<\|speaker:(\d+)\|>")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def split_into_chunks(text: str, char_limit: int) -> list[str]:
    """
    Split `text` into chunks no longer than `char_limit` characters,
    breaking on sentence boundaries where possible. If a chunk does not
    start with a <|speaker:N|> tag (because the split happened mid-turn),
    prefix it with the last active speaker tag so the voice doesn't
    silently reset to speaker 0.
    """
    if len(text) <= char_limit:
        return [text]

    sentences = _SENTENCE_SPLIT_RE.split(text)

    chunks: list[str] = []
    current = ""
    last_speaker_tag = ""

    for sentence in sentences:
        candidate = f"{current} {sentence}".strip() if current else sentence

        if len(candidate) > char_limit and current:
            chunks.append(current.strip())
            last_speaker_tag = _last_speaker_tag(current, last_speaker_tag)
            current = sentence
        else:
            current = candidate

    if current.strip():
        chunks.append(current.strip())

    # Ensure every chunk after the first carries an explicit speaker tag
    # at its start if the original turn was split mid-way.
    fixed_chunks: list[str] = []
    running_tag = ""
    for chunk in chunks:
        if not chunk.lstrip().startswith("<|speaker:") and running_tag:
            chunk = f"{running_tag}{chunk}"
        fixed_chunks.append(chunk)
        running_tag = _last_speaker_tag(chunk, running_tag)

    return fixed_chunks


def _last_speaker_tag(text: str, fallback: str) -> str:
    matches = list(_SPEAKER_TAG_RE.finditer(text))
    if matches:
        return matches[-1].group(0)
    return fallback
