"""Shared job settings for separation, encoding, and the desktop window."""

from dataclasses import dataclass

from .backend_i18n import msg


_BITRATES = [(str(value), f"{value} kbps") for value in (128, 192, 256, 320)]
QUALITY_OPTIONS = {
    "wav": [("16", "16-bit PCM"), ("24", "24-bit PCM"), ("32f", "32-bit float")],
    "flac": [("16", "16-bit 무손실"), ("24", "24-bit 무손실")],
    **{fmt: _BITRATES.copy() for fmt in ("mp3", "aac", "m4a", "mp4", "mkv")},
}
STEMS = {
    "2": ("vocals", "accompaniment"),
    "4": ("vocals", "drums", "bass", "other"),
    "6": ("vocals", "drums", "bass", "other", "guitar", "piano"),
}
VOCAL_ROFORMERS = ("bs_roformer", "mel_roformer")
FIXED_MODES = {**dict.fromkeys(VOCAL_ROFORMERS, "2"), "roformer_6s": "6", "ensemble": "2"}
MODELS = ("htdemucs_ft", "htdemucs", "htdemucs_6s", "mdx_extra", *FIXED_MODES)


@dataclass
class Options:
    model: str = "htdemucs_ft"
    stem_mode: str = "2"
    vocals_only: bool = False
    shifts: int = 1
    overlap: float = 0.50
    device: str = "auto"
    output_kind: str = "audio"
    audio_format: str = "wav"
    video_format: str = "mp4"
    quality: str = "24"
    output_dir: str = ""
    selected_stem: str = "all"
    separation_strength: int = 100
    bleed_reduction_db: int = 6
    accompaniment_method: str = "sum"
    auto_reduction: bool = False
    protect_quiet: bool = True
    low_reduction_pct: int = 100
    mid_reduction_pct: int = 100
    high_reduction_pct: int = 100
    seed: int | None = 0

    @classmethod
    def from_saved(cls, values: dict):
        # A pre-1.3 preset used random shifts and the original full-band cut.
        if not isinstance(values, dict):
            raise TypeError("Expected a settings object")
        if values and "seed" not in values:
            values = {"overlap": 0.25, "protect_quiet": False, "seed": None, **values}
        options = cls(**values)
        options.validate()
        return options

    @property
    def format(self) -> str:
        return self.video_format if self.output_kind == "video" else self.audio_format

    def validate(self) -> None:
        if self.model not in MODELS or self.stem_mode not in STEMS:
            raise ValueError(msg("분리 모델과 스템 구성을 다시 선택해 주세요."))
        if self.stem_mode == "6" and self.model not in ("htdemucs_6s", "roformer_6s"):
            raise ValueError(msg("6스템 분리에는 6스템 모델이 필요합니다."))
        if self.model in FIXED_MODES and self.stem_mode != FIXED_MODES[self.model]:
            raise ValueError(msg("선택한 모델과 스템 수의 조합을 지원하지 않습니다."))
        if self.accompaniment_method not in ("sum", "subtract", "blend"):
            raise ValueError(msg("반주 생성 방식을 확인해 주세요."))
        if self.seed is not None and (type(self.seed) is not int or not 0 <= self.seed <= 2147483647):
            raise ValueError(msg("시드는 0~2147483647 사이의 정수로 설정해 주세요."))
        bands = (self.low_reduction_pct, self.mid_reduction_pct, self.high_reduction_pct)
        if any(type(p) is not int or not 0 <= p <= 100 for p in bands):
            raise ValueError(msg("대역별 억제 비율은 0~100% 사이의 정수로 설정해 주세요."))
        if type(self.auto_reduction) is not bool or type(self.protect_quiet) is not bool:
            raise ValueError(msg("잔여음 억제 설정을 확인해 주세요."))
        if self.selected_stem != "all" and self.selected_stem not in STEMS[self.stem_mode]:
            raise ValueError(msg("선택한 스템이 현재 분리 모드에 없습니다."))
        if self.vocals_only and self.selected_stem not in ("all", "vocals"):
            raise ValueError(msg("보컬만 저장할 때는 보컬 스템을 선택해 주세요."))
        if self.device not in ("auto", "cuda", "cpu"):
            raise ValueError(msg("연산 장치를 다시 선택해 주세요."))
        if (type(self.shifts) is not int or not 0 <= self.shifts <= 10
                or type(self.overlap) not in (int, float) or not 0 <= self.overlap <= 0.99):
            raise ValueError(msg("Shifts 또는 Overlap 값이 범위를 벗어났습니다."))
        if type(self.separation_strength) is not int or not 0 <= self.separation_strength <= 100:
            raise ValueError(msg("분리 강도는 0~100% 사이의 정수로 설정해 주세요."))
        if type(self.bleed_reduction_db) is not int or not 0 <= self.bleed_reduction_db <= 24:
            raise ValueError(msg("잔여음 억제는 0~24 dB 사이의 정수로 설정해 주세요."))
        if self.output_kind not in ("audio", "video"):
            raise ValueError(msg("내보낼 파일 유형을 선택해 주세요."))
        if self.video_format not in ("mp4", "mkv") or self.audio_format not in ("wav", "flac", "mp3", "aac", "m4a"):
            raise ValueError(msg("지원하지 않는 파일 형식입니다."))
        if self.quality not in dict(QUALITY_OPTIONS[self.format]):
            raise ValueError(msg("현재 형식에 맞는 음질을 선택해 주세요."))
