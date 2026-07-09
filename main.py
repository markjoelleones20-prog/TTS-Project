#!/usr/bin/env python3
"""
pdf2speech -- convert a tagged PDF script into one WAV file per page
using Fish Audio S2.1 Pro multi-speaker text-to-speech.

Usage:
    python main.py input.pdf --config config.yaml --outdir output/

Your PDF's text should already contain Fish Audio tags, e.g.:
    <|speaker:0|>Welcome to the show. [excited] I can't wait to start.
    <|speaker:1|>[laughs] Neither can I. (break) Let's dive right in.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml
from dotenv import load_dotenv

from chunker import split_into_chunks
from pdf_extractor import detect_speaker_indices, extract_pages
from tts_generator import SpeakerVoice, TTSGenerator


def load_config(config_path: str) -> dict:
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def build_speakers(config: dict, config_dir: Path) -> dict[int, SpeakerVoice]:
    speakers: dict[int, SpeakerVoice] = {}
    for idx, spec in config.get("speakers", {}).items():
        idx = int(idx)
        reference_audio_path = spec.get("reference_audio")
        if reference_audio_path and not Path(reference_audio_path).is_absolute():
            reference_audio_path = str((config_dir / reference_audio_path).resolve())

        speakers[idx] = SpeakerVoice(
            reference_id=spec.get("reference_id"),
            reference_audio_path=reference_audio_path,
            reference_text=spec.get("reference_text"),
        )

        if speakers[idx].reference_id is None and speakers[idx].reference_audio_path is None:
            raise ValueError(f"Speaker {idx} in config.yaml needs a reference_id or reference_audio")
        if speakers[idx].reference_audio_path and not Path(speakers[idx].reference_audio_path).exists():
            raise FileNotFoundError(
                f"Speaker {idx}'s reference_audio not found: {speakers[idx].reference_audio_path}"
            )
    return speakers


def main() -> int:
    parser = argparse.ArgumentParser(description="Convert a tagged PDF to per-page speech using Fish Audio S2.1 Pro.")
    parser.add_argument("pdf", help="Path to the input PDF file")
    parser.add_argument("--config", default="config.yaml", help="Path to config.yaml (default: config.yaml)")
    parser.add_argument("--outdir", default="output", help="Directory to write WAV files to (default: output/)")
    parser.add_argument("--pages", default=None, help="Optional page range to process, e.g. '1-5' or '3,7,9'")
    parser.add_argument("--dry-run", action="store_true", help="Extract and print text per page without calling the API")
    args = parser.parse_args()

    load_dotenv()

    pdf_path = Path(args.pdf)
    if not pdf_path.exists():
        print(f"Error: PDF not found: {pdf_path}", file=sys.stderr)
        return 1

    config_path = Path(args.config)
    if not config_path.exists():
        print(f"Error: config not found: {config_path}", file=sys.stderr)
        return 1

    config = load_config(str(config_path))
    out_dir = Path(args.outdir)
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"Extracting text from {pdf_path}...")
    pages = extract_pages(str(pdf_path))
    if not pages:
        print("No text found in PDF (is it a scanned/image-only PDF? OCR it first).", file=sys.stderr)
        return 1
    print(f"Found {len(pages)} page(s) with text.")

    wanted_pages = _parse_page_selector(args.pages, [p.page_number for p in pages])
    pages = [p for p in pages if p.page_number in wanted_pages] if wanted_pages else pages

    if args.dry_run:
        for page in pages:
            print(f"\n--- Page {page.page_number} ---\n{page.text}\n")
        return 0

    chunk_limit = config.get("chunk_char_limit", 1800)
    speakers = build_speakers(config, config_path.parent)

    generator = TTSGenerator(
        speakers=speakers,
        model=config.get("model", "s2.1-pro"),
        audio_format=config.get("format", "wav"),
        sample_rate=config.get("sample_rate", 44100),
        normalize=config.get("normalize", True),
    )

    ext = config.get("format", "wav")
    for page in pages:
        out_path = out_dir / f"page_{page.page_number:04d}.{ext}"
        print(f"\nPage {page.page_number}: {len(page.text)} chars -> {out_path.name}")

        chunks = split_into_chunks(page.text, chunk_limit)
        if len(chunks) > 1:
            print(f"  Split into {len(chunks)} chunks (page exceeds {chunk_limit} chars)")

        speaker_indices = detect_speaker_indices(page.text)
        audio_bytes = generator.synthesize_chunks(chunks, speaker_indices)

        out_path.write_bytes(audio_bytes)
        print(f"  Saved {out_path} ({len(audio_bytes)} bytes)")

    print(f"\nDone. {len(pages)} audio file(s) written to {out_dir}/")
    return 0


def _parse_page_selector(spec: str | None, available: list[int]) -> set[int] | None:
    if not spec:
        return None
    selected: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            start, end = part.split("-")
            selected.update(range(int(start), int(end) + 1))
        else:
            selected.add(int(part))
    return selected & set(available)


if __name__ == "__main__":
    sys.exit(main())
