import os
import subprocess
import threading
import time
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from PySide6.QtCore import QSettings, QUrl
from PySide6.QtWidgets import QApplication

from demucs_gui import media, trial
from demucs_gui.ui import MainWindow, select


RATE = 44100


def make_input(folder):
    path = folder / "source.wav"
    audio = np.random.default_rng(12).uniform(-0.3, 0.3, (18 * RATE, 2)).astype("float32")
    sf.write(path, audio, RATE, subtype="FLOAT")
    return path, audio


def noop(*args):
    pass


def test_excerpt_time_grid_and_end_of_file(tmp_path):
    source, audio = make_input(tmp_path)
    info = media.probe(source)
    for start, frames in [(3450, 10 * RATE), (15750, round(2.25 * RATE))]:
        dest = tmp_path / f"{start}.wav"
        media.decode_excerpt(source, dest, info, start, 10, noop, lambda: False)
        cut, rate = sf.read(dest, dtype="float32")
        offset = round(start * RATE / 1000)
        assert rate == RATE and len(cut) == frames
        np.testing.assert_array_equal(cut, audio[offset:offset + frames])
    dest = tmp_path / "invalid.wav"
    with pytest.raises(ValueError):
        media.decode_excerpt(source, dest, info, 18000, 10, noop, lambda: False)
    with pytest.raises(InterruptedError):
        media.decode_excerpt(source, dest, info, 0, 10, noop, lambda: True)
    assert not dest.exists()


def test_video_trial_includes_delayed_audio_at_its_original_time(tmp_path):
    source, audio = make_input(tmp_path)
    video = tmp_path / "offset.mkv"
    subprocess.run([media._binary("ffmpeg"), "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                    "color=s=64x64:r=5:d=21", "-itsoffset", "0.4", "-i", str(source),
                    "-c:v", "libx264", "-bf", "0", "-c:a", "pcm_f32le", "-output_ts_offset", "3",
                    str(video)], check=True)
    info = media.probe(video)
    for start in (0, 2400, 17500):
        dest = tmp_path / f"video-{start}.wav"
        media.decode_excerpt(video, dest, info, start, 10, noop, lambda: False)
        result = sf.read(dest, dtype="float32")[0]
        offset = round(start * RATE / 1000)
        timeline = np.pad(audio, ((round(.4 * RATE), round(2.6 * RATE)), (0, 0)))
        expected = timeline[offset:offset + 10 * RATE]
        assert result.shape == expected.shape
        # Matroska stream timestamps have millisecond precision.
        # Compare signal alignment to one container tick at a stream seek.
        from scipy.signal import correlate
        i = 30000
        ref = expected[i:i + 4000, 0]
        if np.any(ref):
            j = np.argmax(correlate(result[i - 50:i + 4050, 0], ref, mode="valid"))
            assert abs(j - 50) <= 44
        if start == 0:
            assert not result[:round(.4 * RATE)].any()
        if start == 17500:
            assert not result[-RATE:].any()


@pytest.fixture
def window(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "isolated-trial.ini"), QSettings.Format.IniFormat)
    settings.setValue("language", "en")
    win = MainWindow(settings)
    win.preview.audio.setMuted(True)
    yield win
    if win.trial_worker:
        win.trial_worker.stop.set()
        wait_until(lambda: win.trial_worker is None)
    win.close()
    app.processEvents()


def wait_until(condition):
    limit = time.monotonic() + 10
    while time.monotonic() < limit and not condition():
        QApplication.processEvents()
        time.sleep(.01)
    assert condition()


def test_trial_ab_preserves_absolute_position_and_queue_results(window, tmp_path):
    source, raw = make_input(tmp_path)
    window.add_files([source])
    entry = window.entries[0]
    prior = tmp_path / "completed.wav"
    sf.write(prior, raw, RATE, subtype="FLOAT")
    entry.outputs = {"vocals": prior}
    window.selection_changed()
    preview = window.preview
    select(preview.tracks, str(source))
    wait_until(lambda: preview.player.duration() == 18000 and preview.pending is None)
    preview.player.setPosition(3400)
    window.options_panel.separation_strength.setValue(0)
    preview.trial_seconds.setValue(10)
    preview.run_trial.click()
    assert not window.start.isEnabled()
    wait_until(lambda: window.trial_worker is None and preview.trial is not None and preview.pending is None)
    result = preview.trial
    assert result.start_ms == 3400 and result.duration_ms == 10000
    assert entry.status == "대기" and entry.outputs == {"vocals": prior}
    assert Path(window.trial_dir.name) in result.outputs["vocals"].parents
    np.testing.assert_array_equal(sf.read(result.original, dtype="float32")[0], raw[149940:590940])
    assert preview.player.source() == QUrl.fromLocalFile(str(result.outputs["vocals"]))
    preview.player.setPosition(2300)
    preview.play.click()
    wait_until(preview.player.isPlaying)
    preview.compare.click()
    wait_until(lambda: preview.pending is None and preview.player.isPlaying())
    assert preview.player.source() == QUrl.fromLocalFile(str(result.original))
    assert 5550 <= preview.timeline_position() <= 6500
    preview.compare.click()
    wait_until(lambda: preview.pending is None and preview.player.isPlaying())
    assert preview.player.source() == QUrl.fromLocalFile(str(result.outputs["vocals"]))
    preview.player.pause()
    tmp = Path(window.trial_dir.name)
    window.close()
    assert not tmp.exists() and prior.exists() and source.exists()


def test_cancellation_blocks_parallel_batch_and_removes_trial_files(window, tmp_path, monkeypatch):
    source, _ = make_input(tmp_path)
    window.add_files([source])
    entered = threading.Event()
    def block(path, work, start, duration, opts, progress, cancelled):
        (work / "partial.tmp").touch()
        entered.set()
        deadline = time.monotonic() + 8
        while not cancelled() and time.monotonic() < deadline:
            time.sleep(.01)
        raise InterruptedError()
    monkeypatch.setattr(trial, "separate_trial", block)
    window.preview.run_trial.click()
    wait_until(entered.is_set)
    tmp = Path(window.trial_dir.name)
    window.start_batch()
    assert not window.active and not window.start.isEnabled()
    window.preview.run_trial.click()
    wait_until(lambda: window.trial_worker is None)
    assert not tmp.exists() and window.start.isEnabled()
    assert window.entries[0].status == "대기" and not window.entries[0].outputs


def test_new_trial_and_new_batch_release_previous_preview(window, tmp_path, monkeypatch):
    from demucs_gui import pipeline

    source, _ = make_input(tmp_path)
    window.add_files([source])
    window.options_panel.separation_strength.setValue(0)
    pane = window.preview
    pane.trial_seconds.setValue(30)
    pane.run_trial.click()
    wait_until(lambda: window.trial_worker is None and pane.trial and pane.pending is None)
    assert pane.trial.duration_ms == 18000
    first_dir = Path(window.trial_dir.name)
    select(window.language_box, "ko")
    assert pane.run_trial.text() == "시험 분리" and pane.trial_seconds.suffix() == "초"
    assert "시험" in pane.tracks.currentText()
    pane.player.setPosition(4000)
    pane.trial_seconds.setValue(10)
    pane.run_trial.click()
    wait_until(lambda: window.trial_worker is None and pane.trial and pane.pending is None)
    assert not first_dir.exists()
    assert pane.trial.start_ms == 4000 and pane.trial.duration_ms == 10000
    second_dir = Path(window.trial_dir.name)
    monkeypatch.setattr(pipeline, "process_file", lambda *args: {"vocals": source})
    window.start_batch()
    wait_until(lambda: not window.active)
    assert not second_dir.exists() and window.trial_dir is None and pane.trial is None
    assert window.entries[0].outputs == {"vocals": source}
