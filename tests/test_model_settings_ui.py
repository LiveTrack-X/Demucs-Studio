import json
import os

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from demucs_gui.ui import MainWindow, select


@pytest.fixture(scope="module")
def app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


def test_model_modes_and_instrumental_method(app, tmp_path):
    settings = QSettings(str(tmp_path / "modes.ini"), QSettings.IniFormat)
    settings.setValue("language", "ko")
    window = MainWindow(settings)
    panel = window.options_panel
    select(panel.accompaniment, "blend")
    for model, mode, size in [("bs_roformer", "2", "639 MB"), ("mel_roformer", "2", "1,008 MB"),
                              ("roformer_6s", "6", "699 MB"), ("ensemble", "2", "639 MB")]:
        panel.model.buttons[model].click()
        assert panel.license_note.isHidden() == (model != "roformer_6s")
        if model == "roformer_6s":
            assert "라이선스" in panel.license_note.text()
            assert "https://huggingface.co/koidn/BS-RoFormer-SW-6stem#license" in panel.license_note.text()
            assert panel.license_note.openExternalLinks()
            select(window.language_box, "en")
            assert "no stated license" in panel.license_note.text()
            assert "{url}" not in panel.license_note.text()
            select(window.language_box, "ko")
        assert panel.mode.value() == mode
        assert [k for k, b in panel.mode.buttons.items() if b.isEnabled()] == [mode]
        assert panel.accompaniment.isEnabled() == (model == "ensemble")
        if model in ("bs_roformer", "mel_roformer"):
            assert panel.options().accompaniment_method == "subtract"
        if model == "roformer_6s":
            select(panel.stem, "piano")
            assert panel.options().selected_stem == "piano"
        if model == "ensemble":
            assert panel.options().accompaniment_method == "blend"
            assert panel.options().selected_stem == "all"
        assert size in panel.model_note.text()
        panel.options().validate()
    select(window.language_box, "en")
    assert "Demucs FT" in panel.model_note.text()
    assert panel.accompaniment.currentText() == "Blend both methods"
    assert panel.auto_reduction.text() == "Adaptive bleed reduction"
    panel.model.buttons["htdemucs_6s"].click()
    for mode in ("4", "2", "6"):
        panel.mode.buttons[mode].click()
        assert (panel.options().model, panel.options().stem_mode) == ("htdemucs_6s", mode)
    window.close()


@pytest.mark.parametrize("model", ["bs_roformer", "mel_roformer"])
@pytest.mark.parametrize("method", ["sum", "subtract", "blend"])
def test_demucs_method_survives_restart_with_vocal_model(app, tmp_path, model, method):
    ini = str(tmp_path / "method.ini")
    window = MainWindow(QSettings(ini, QSettings.IniFormat))
    panel = window.options_panel
    select(panel.accompaniment, method)
    panel.model.buttons[model].click()
    assert panel.options().accompaniment_method == "subtract"
    window.close()
    restored = MainWindow(QSettings(ini, QSettings.IniFormat))
    panel = restored.options_panel
    assert panel.options().model == model
    assert panel.options().accompaniment_method == "subtract"
    panel.model.buttons["htdemucs_ft"].click()
    assert panel.options().accompaniment_method == method
    restored.close()


def test_quality_profiles_preserve_destination_and_supported_stem(app, tmp_path):
    window = MainWindow(QSettings(str(tmp_path / "profiles.ini"), QSettings.IniFormat))
    panel = window.options_panel
    assert (panel.options().overlap, panel.options().seed, panel.options().protect_quiet) == (0.50, 0, True)
    panel.kind_buttons["video"].click()
    panel.format.buttons["mkv"].click()
    panel.quality.buttons["192"].click()
    panel.folder.setText(str(tmp_path))
    select(panel.device, "cpu")
    select(panel.stem, "accompaniment")
    for key, model, shifts, overlap, reduction, auto in [
        ("fast", "htdemucs", 1, 0.25, 0, False),
        ("balanced", "htdemucs_ft", 1, 0.5, 6, False),
        ("precise", "htdemucs_ft", 2, 0.5, 6, False),
        ("natural", "htdemucs_ft", 1, 0.5, 0, False),
        ("ensemble", "ensemble", 1, 0.5, 6, True),
    ]:
        select(panel.presets, "builtin/" + key)
        panel.apply_button.click()
        opts = panel.options()
        opts.validate()
        assert (opts.model, opts.shifts, opts.overlap, opts.bleed_reduction_db, opts.auto_reduction) == (
            model, shifts, overlap, reduction, auto)
        assert (opts.format, opts.quality, opts.output_dir, opts.device) == ("mkv", "192", str(tmp_path), "cpu")
        assert (opts.selected_stem, opts.protect_quiet, opts.seed) == ("accompaniment", True, 0)
        assert panel.cleanup.isEnabled() == bool(reduction)
    window.close()


def test_old_settings_migrate_and_new_controls_round_trip(app, tmp_path, monkeypatch):
    ini = str(tmp_path / "old.ini")
    settings = QSettings(ini, QSettings.IniFormat)
    legacy = {"selected_stem": "vocals", "vocals_only": True, "device": "cpu"}
    settings.setValue("options", json.dumps(legacy))
    settings.setValue("userPresets", json.dumps({"old": {"options": legacy, "qualities": {}}}))
    window = MainWindow(settings)
    panel = window.options_panel
    assert (panel.options().seed, panel.options().protect_quiet, panel.options().overlap) == (None, False, 0.25)
    assert not panel.seed.isEnabled()
    panel.fixed_seed.click()
    panel.seed.setValue(2147483647)
    panel.protect_quiet.click()
    panel.auto_reduction.click()
    for spin, amount in zip(panel.band_levels.values(), (0, 45, 83)):
        spin.setValue(amount)
    select(panel.accompaniment, "blend")
    panel.model.buttons["ensemble"].click()
    panel.separation_strength.setValue(0)
    assert not panel.auto_reduction.isEnabled() and not panel.band_levels["high"].isEnabled()
    panel.separation_strength.setValue(75)
    assert panel.auto_reduction.isEnabled() and panel.band_levels["high"].isEnabled()
    opts = panel.options()
    assert (opts.low_reduction_pct, opts.mid_reduction_pct, opts.high_reduction_pct) == (0, 45, 83)
    assert (opts.auto_reduction, opts.protect_quiet, opts.seed) == (True, True, 2147483647)
    monkeypatch.setattr(panel, "ask_preset_name", lambda: "Live")
    panel.save_button.click()
    window.close()
    restored = MainWindow(QSettings(ini, QSettings.IniFormat))
    panel = restored.options_panel
    assert panel.options() == opts
    select(panel.presets, "user/old")
    panel.apply_button.click()
    assert (panel.options().seed, panel.options().protect_quiet, panel.options().overlap) == (None, False, 0.25)
    select(panel.presets, "user/Live")
    panel.apply_button.click()
    assert panel.options() == opts
    restored.close()
