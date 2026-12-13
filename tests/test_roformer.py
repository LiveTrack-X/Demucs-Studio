"""Exercise the production windowing, output order and ensemble without downloads."""

from dataclasses import replace

import numpy as np
import pytest
import soundfile as sf
import torch

from demucs_gui import engine, roformer
from demucs_gui.config import Options
from demucs_gui.roformer_net import _mel_indices


def noop(*_):
    return False


def test_mel_filters_cover_every_bin_at_most_twice():
    indices, widths = _mel_indices()
    assert len(widths) == 60 and widths[:2] == [7, 6] and widths[-2:] == [122, 130]
    counts = np.bincount(indices)
    assert len(counts) == 1025 and counts.min() == 1 and counts.max() == 2


@pytest.fixture
def track(tmp_path, monkeypatch):
    path = tmp_path / "input.wav"
    audio = np.random.default_rng(12).uniform(-0.5, 0.5, (402001, 2)).astype("float32")
    sf.write(path, audio, 44100, subtype="FLOAT")

    class Predictor:
        def predict(self, mix, heads, cancelled):
            return torch.stack([mix * ((head + 1) / 8) for head in heads])

    monkeypatch.setattr(roformer, "_load", lambda *_: Predictor())
    return path, audio


@pytest.mark.parametrize("model", ["bs_roformer", "mel_roformer", "roformer_6s", "ensemble"])
def test_channel_order_timing_and_ensemble(track, model, tmp_path, monkeypatch):
    source, mix = track
    settings = Options(model=model, device="cpu", shifts=2, overlap=0.5,
                       stem_mode="6" if model == "roformer_6s" else "2")

    def partner(path, work_dir, config, report, cancelled):
        assert config.model == "htdemucs_ft"
        result = {"vocals": work_dir / "vocals.wav", "accompaniment": work_dir / "other.wav"}
        for key, factor in [("vocals", 0.5), ("accompaniment", 0.5)]:
            sf.write(result[key], mix * factor, 44100, subtype="FLOAT")
        report(1, "done")
        return result

    monkeypatch.setattr(engine, "_demucs", partner)
    progress = []
    stems = engine.separate(source, tmp_path, settings, lambda f, _: progress.append(f), noop)
    assert progress == sorted(progress) and progress[-1] == pytest.approx(1)
    if model == "roformer_6s":
        factors = dict(bass=1/8, drums=2/8, other=3/8, vocals=4/8, guitar=5/8, piano=6/8)
    else:
        vocal = 0.3125 if model == "ensemble" else 0.125
        factors = dict(vocals=vocal, accompaniment=1-vocal)
    assert set(stems) == set(factors)
    for key, factor in factors.items():
        actual, rate = sf.read(stems[key])
        assert rate == 44100
        np.testing.assert_allclose(actual, mix * factor, rtol=0, atol=2e-7)
    solo = "piano" if model == "roformer_6s" else "accompaniment"
    paths = engine.separate(source, tmp_path, replace(settings, selected_stem=solo), noop, noop)
    assert set(paths) == {solo}
    np.testing.assert_array_equal(sf.read(paths[solo])[0], sf.read(stems[solo])[0])


def test_cleanup_after_partial_prediction(track, tmp_path):
    source, _ = track
    stop = False

    def progress(fraction, _):
        nonlocal stop
        stop = fraction > 0.05

    with pytest.raises(InterruptedError):
        engine.separate(source, tmp_path, Options(model="bs_roformer", device="cpu"), progress, lambda: stop)
    assert list(tmp_path.iterdir()) == [source]
