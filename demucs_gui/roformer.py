"""Lazy model acquisition and bounded-memory, stereo RoFormer prediction."""

import random
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp

import numpy as np
import soundfile as sf
import torch
import torch.nn.functional as F

from . import engine
from .backend_i18n import msg
from .config import STEMS
from .roformer_net import RoFormer


_UVR = "https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/"
CHECKPOINTS = {
    "bs_roformer": (
        _UVR + "model_bs_roformer_ep_317_sdr_12.9755.ckpt",
        "5b84f37e8d444c8cb30c79d77f613a41c05868ff9c9ac6c7049c00aefae115aa",
    ),
    "mel_roformer": (
        _UVR + "model_mel_band_roformer_ep_3005_sdr_11.4360.ckpt",
        "21b9d0958e35b8ebfbe2afe69bbd5444e5ffe2f5d80ae0d583b833d2f3c0d139",
    ),
    "roformer_6s": (
        "https://huggingface.co/koidn/BS-RoFormer-SW-6stem/resolve/"
        "833a625f574bc9db538447bcc3a43c0d2f28bd70/BS-Rofo-SW-Fixed.ckpt",
        "24e7d35ee9c64415673d3fd33e06a67cac2c103c5df6267ba1576459c775916e",
    ),
}
# Checkpoint head order, independent of the display order and Demucs' order.
SW_HEADS = ("bass", "drums", "other", "vocals", "guitar", "piano")


def _load(name, device, notify, cancelled):
    url, digest = CHECKPOINTS[name]
    cache = Path(torch.hub.get_dir()) / "checkpoints"
    notify(0, msg("모델 확인 중"))
    try:
        path = engine._checkpoint(url, cache, notify, cancelled, sha256=digest)
    except InterruptedError:
        raise
    except OSError as error:
        raise RuntimeError(msg("모델 다운로드 실패 · {detail}", detail=str(error))) from error
    engine._check_cancel(cancelled)
    return RoFormer(path, name, device)


def _predict_track(source, writers, options, device, model, partners, progress, cancelled):
    six = options.model == "roformer_6s"
    heads = [SW_HEADS.index(key) for key in writers] if six else [0]
    repeats = max(1, options.shifts)
    chunk = 588800 if six else 352800
    offsets = [random.randrange(11025) for _ in range(repeats)] if options.shifts else [0]

    def predict(audio, start, flush):
        mix = torch.from_numpy(audio.T.copy()).to(device)
        if not torch.isfinite(mix).all():
            raise ValueError(msg("입력 오디오에 유효하지 않은 샘플이 있습니다."))
        estimate = mix.new_zeros(len(heads), 2, len(audio))
        for i, offset in enumerate(offsets):
            engine._check_cancel(cancelled)
            # Keep the output aligned even for a very short file or a shifted last window.
            right = max(0, chunk - len(audio) - offset)
            padded = F.pad(mix, (offset, right))
            prediction = model.predict(padded, heads, cancelled)
            estimate += prediction[..., offset:offset + len(audio)]
            progress((start + flush * (i + 1) / repeats) / source.frames)
        estimate /= repeats
        if not six:
            vocals = estimate[0]
            estimate = torch.stack([vocals if key == "vocals" else mix - vocals for key in writers])
        output = estimate.cpu().numpy()
        for row, stem in enumerate(partners):
            stem.seek(start)
            block = stem.read(len(audio), dtype="float32", always_2d=True)
            if len(block) != len(audio):
                raise RuntimeError(msg("완성된 스템의 샘플 수가 입력과 다릅니다."))
            output[row] = (output[row] + block.T) * 0.5
        return output

    engine._overlap_add(source, list(writers.values()), chunk, options.overlap, predict, cancelled)


def separate(input_pcm, work_dir, options, progress, cancelled):
    options.validate()
    device, label = engine._device(options, progress)
    ensemble = options.model == "ensemble"
    name = "bs_roformer" if ensemble else options.model
    selected = "vocals" if options.vocals_only else options.selected_stem
    keys = STEMS[options.stem_mode] if selected == "all" else (selected,)
    work_dir.mkdir(parents=True, exist_ok=True)
    with sf.SoundFile(input_pcm) as source, ExitStack() as stack:
        if source.frames <= 0 or source.channels != 2 or source.samplerate != engine.SAMPLE_RATE:
            raise ValueError(msg("44.1 kHz 스테레오 PCM 입력이 필요합니다."))
        partners = []
        start = 0
        if ensemble:
            # Finish and release Demucs before loading RoFormer. Read only the
            # matching windows of its RF64 stems during the second pass.
            partner_dir = stack.enter_context(TemporaryDirectory(dir=work_dir))
            demucs = engine.separate(input_pcm, Path(partner_dir), replace(options, model="htdemucs_ft"),
                                     lambda f, text: progress(0.5 * f, text), cancelled)
            partners = [stack.enter_context(sf.SoundFile(demucs[key])) for key in keys]
            start = 0.5

        def loading(fraction, text):
            progress(start + 0.05 * fraction, text)

        model = _load(name, device, loading, cancelled)
        status = msg("모델 결과를 결합하는 중") if ensemble else msg("{device} · 스템 분리 중", device=label)

        def report(fraction):
            progress(start + 0.05 + (0.95 - start) * fraction, status)

        fmt = "RF64" if source.frames * 8 + 4096 >= 2**32 else "WAV"
        folder = Path(mkdtemp(prefix="stems-", dir=work_dir))
        paths = {key: folder / f"{key}.wav" for key in keys}
        try:
            with ExitStack() as outputs:
                writers = {key: outputs.enter_context(sf.SoundFile(path, "w", engine.SAMPLE_RATE, 2,
                                                                  subtype="FLOAT", format=fmt))
                           for key, path in paths.items()}
                _predict_track(source, writers, options, device, model, partners, report, cancelled)
                engine._check_cancel(cancelled)
                if any(writer.tell() != source.frames for writer in writers.values()):
                    raise RuntimeError(msg("완성된 스템의 샘플 수가 입력과 다릅니다."))
        except BaseException:
            for path in paths.values():
                path.unlink(missing_ok=True)
            folder.rmdir()
            raise
    return paths
