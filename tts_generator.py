"""
Wraps the Fish Audio S2.1 Pro API (via the official `fish-audio-sdk`
package) for multi-speaker, tag-aware text-to-speech generation.
"""

from __future__ import annotations

import io
import time
from dataclasses import dataclass

from fishaudio import FishAudio
from fishaudio.exceptions import FishAudioError, RateLimitError
from fishaudio.types import ReferenceAudio, TTSConfig

try:
    from pydub import AudioSegment
except ImportError:  # pydub is only needed when a page is split into
    AudioSegment = None  # multiple chunks that must be stitched together.


@dataclass
class SpeakerVoice:
    reference_id: str | None = None
    reference_audio_path: str | None = None
    reference_text: str | None = None


class TTSGenerator:
    def __init__(
        self,
        speakers: dict[int, SpeakerVoice],
        model: str = "s2.1-pro",
        audio_format: str = "wav",
        sample_rate: int = 44100,
        normalize: bool = True,
        max_retries: int = 3,
    ):
        self.client = FishAudio()  # reads FISH_API_KEY from the environment
        self.speakers = speakers
        self.model = model
        self.audio_format = audio_format
        self.sample_rate = sample_rate
        self.normalize = normalize
        self.max_retries = max_retries

        # Pre-load any local reference audio files once, up front, so we
        # don't re-read the same WAV from disk for every chunk.
        self._reference_bytes: dict[int, bytes] = {}
        for idx, voice in speakers.items():
            if voice.reference_audio_path:
                with open(voice.reference_audio_path, "rb") as f:
                    self._reference_bytes[idx] = f.read()

    def _build_references(self, indices_used: set[int]) -> tuple[list[ReferenceAudio], str | None]:
        """
        Build the ordered `references` list Fish Audio expects, where
        list position N corresponds to <|speaker:N|> in the text.

        If every speaker used maps to a single Fish `reference_id`
        (a saved voice), we take a shortcut and return that id directly
        instead (only valid for a single-speaker chunk).
        """
        if not indices_used:
            indices_used = {0}

        highest = max(indices_used)
        references: list[ReferenceAudio] = []

        for i in range(highest + 1):
            voice = self.speakers.get(i)
            if voice is None:
                raise ValueError(
                    f"Text references <|speaker:{i}|> but no speaker {i} "
                    "is configured in config.yaml"
                )
            if voice.reference_id:
                # Mixing saved reference_ids with on-the-fly cloning isn't
                # supported in a single call; convert saved ids to inline
                # references by cloning is not possible without local
                # audio, so we require local audio for any speaker that
                # takes part in a multi-speaker chunk together with others.
                if len(indices_used) > 1:
                    raise ValueError(
                        f"Speaker {i} is configured with reference_id, but "
                        "multi-speaker generation in a single request needs "
                        "reference_audio for every participating speaker. "
                        "Provide reference_audio for all speakers, or keep "
                        "this speaker's turns on their own (single-speaker) pages."
                    )
                return [], voice.reference_id
            references.append(
                ReferenceAudio(
                    audio=self._reference_bytes[i],
                    text=voice.reference_text or "",
                )
            )
        return references, None

    def synthesize(self, text: str, speaker_indices: set[int]) -> bytes:
        """Call Fish Audio once for a single chunk of text and return raw audio bytes."""
        references, single_reference_id = self._build_references(speaker_indices)

        config = TTSConfig(
            format=self.audio_format,
            sample_rate=self.sample_rate,
            normalize=self.normalize,
        )

        last_error: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                if single_reference_id:
                    return self.client.tts.convert(
                        text=text,
                        reference_id=single_reference_id,
                        config=config,
                        model=self.model,
                    )
                return self.client.tts.convert(
                    text=text,
                    references=references,
                    config=config,
                    model=self.model,
                )
            except RateLimitError as e:
                last_error = e
                wait = 2**attempt
                print(f"  Rate limited, retrying in {wait}s (attempt {attempt}/{self.max_retries})...")
                time.sleep(wait)
            except FishAudioError as e:
                last_error = e
                print(f"  Fish Audio error on attempt {attempt}/{self.max_retries}: {e}")
                time.sleep(1.5**attempt)

        raise RuntimeError(f"TTS generation failed after {self.max_retries} attempts") from last_error

    def synthesize_chunks(self, chunks: list[str], all_speaker_indices: set[int]) -> bytes:
        """
        Synthesize one or more text chunks belonging to the same page and
        stitch them into a single audio payload.
        """
        if len(chunks) == 1:
            return self.synthesize(chunks[0], all_speaker_indices)

        if AudioSegment is None:
            raise RuntimeError(
                "This page had to be split into multiple chunks, which "
                "requires pydub + ffmpeg to stitch the audio back together. "
                "Install with: pip install pydub  (and ensure ffmpeg is on PATH)"
            )

        combined = AudioSegment.empty()
        for i, chunk in enumerate(chunks, start=1):
            print(f"  Synthesizing chunk {i}/{len(chunks)} ({len(chunk)} chars)...")
            audio_bytes = self.synthesize(chunk, all_speaker_indices)
            segment = AudioSegment.from_file(io.BytesIO(audio_bytes), format=self.audio_format)
            combined += segment

        buf = io.BytesIO()
        combined.export(buf, format=self.audio_format)
        return buf.getvalue()
