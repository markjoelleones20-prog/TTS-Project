# pdf2speech

Convert a tagged PDF script into per-page WAV audio using Fish Audio's
**S2.1 Pro** multi-speaker text-to-speech model.

Your PDF's text should already contain Fish Audio's inline tags:

```
<|speaker:0|>Welcome to the show. [excited] I can't wait to get started.
<|speaker:1|>[laughs] Neither can I. (break) Let's dive right in.
```

- `<|speaker:N|>` switches the active voice (stays in effect until the next tag)
- `[bracket tags]` control emotion/delivery (e.g. `[excited]`, `[whisper]`, `[laughs]`)
- `(paren cues)` control precise paralanguage events (e.g. `(break)`, `(breath)`, `(sigh)`) —
  these require `normalize: false` in `config.yaml`, or Fish Audio may strip them

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env        # then paste your Fish Audio API key into .env
```

Get an API key at https://fish.audio/app/api-keys. `s2.1-pro-free` works for
free (unlimited, Fair Use) if you just want to test this out; switch
`model:` in `config.yaml` to `s2.1-pro` for production SLA.

### Provide speaker voices

Edit `config.yaml`. For each speaker index used in your PDF's `<|speaker:N|>`
tags, provide either:

- `reference_audio`: a short local WAV/MP3 sample of that voice (10-30s is
  plenty) — cloned on-the-fly each run, or
- `reference_id`: the ID of a voice you've already saved via the Fish Audio
  Voice Library or `client.voices.create(...)` — **only** works when that
  speaker appears alone on a page (see note below)

Drop sample files in `voices/` (or point to wherever they live) and reference
them in `config.yaml`:

```yaml
speakers:
  0:
    reference_audio: "voices/narrator.wav"
    reference_text: "Optional transcript of narrator.wav"
  1:
    reference_audio: "voices/character.wav"
```

> **Why `reference_audio` for multi-speaker pages?** Fish Audio generates all
> speakers in a page in a single request by cloning voices on-the-fly from a
> `references` list, where list position 0 maps to `<|speaker:0|>`, position 1
> to `<|speaker:1|>`, etc. A pre-saved `reference_id` can be used only when a
> page has just that one speaker.

## Usage

```bash
# Preview extracted text per page without calling the API (free, no key needed)
python main.py script.pdf --dry-run

# Generate audio for every page
python main.py script.pdf --config config.yaml --outdir output/

# Only pages 3 through 7
python main.py script.pdf --pages 3-7
```

Output: `output/page_0001.wav`, `output/page_0002.wav`, ... one file per PDF page.

## How it works

1. **`pdf_extractor.py`** — pulls text per page with `pdfplumber`, cleaning up
   PDF line-wrap artifacts without disturbing tag syntax.
2. **`chunker.py`** — if a page's text exceeds `chunk_char_limit` (default
   1800 chars), it's split on sentence boundaries. If a split happens
   mid-turn, the last active `<|speaker:N|>` tag is carried into the next
   chunk so the voice doesn't silently reset to speaker 0.
3. **`tts_generator.py`** — calls the Fish Audio S2.1 Pro API (via
   `fish-audio-sdk`) for each chunk, with retries on rate limits/errors.
   Multi-chunk pages are stitched into one file with `pydub` (requires
   `ffmpeg` on your PATH).
4. **`main.py`** — CLI entry point tying it together.

## Notes & limits

- Scanned/image-only PDFs won't yield text — OCR them first (see the `pdf`
  skill / `pytesseract` if you need this).
- `ffmpeg` is required only if a page gets split into multiple chunks
  (install via your OS package manager, e.g. `brew install ffmpeg` or
  `apt install ffmpeg`).
- `s2.1-pro-free` has no throughput/latency SLA — expect to add retry/backoff
  headroom if converting a very large document (the script already retries
  on `RateLimitError`).
