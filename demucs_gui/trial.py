"""Separate one short, temporary clip using the ordinary job pipeline."""

from dataclasses import dataclass, replace
from pathlib import Path

from . import media, pipeline
from .backend_i18n import msg


@dataclass
class TrialResult:
    original: Path
    outputs: dict[str, Path]
    start_ms: int
    duration_ms: int


def separate_trial(path, work, start_ms, seconds, options, progress, cancelled):
    import soundfile as sf

    start_ms = max(0, start_ms)
    original = work / "excerpt.wav"
    media.decode_excerpt(path, original, media.probe(path), start_ms, seconds,
                         lambda f, detail: progress(0.05 * f, detail), cancelled)
    decoded = sf.info(original)
    if not decoded.frames:
        raise ValueError(msg("선택한 위치에 재생할 오디오가 없습니다."))
    options = replace(options, output_dir=str(work / "results"), output_kind="audio",
                      audio_format="wav", quality="32f")
    outputs = pipeline.process_file(original, options,
                                    lambda f, detail: progress(0.05 + 0.95 * f, detail), cancelled)
    return TrialResult(original, outputs, start_ms, round(decoded.frames * 1000 / decoded.samplerate))
