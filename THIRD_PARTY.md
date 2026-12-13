# Third-party software

Demucs Studio is a Windows interface by LiveTrack. The following projects provide its separation engine and media runtime.

| Component | Source and information |
|---|---|
| Demucs 4.0.1 | [Published package](https://pypi.org/project/demucs/4.0.1/), [original MIT-licensed source](https://github.com/facebookresearch/demucs), [author's follow-up repository](https://github.com/adefossez/demucs) |
| RoFormer inference | [BS-RoFormer](https://github.com/lucidrains/BS-RoFormer) and [Music Source Separation Training](https://github.com/ZFTurbo/Music-Source-Separation-Training). The app uses an inference-only PyTorch implementation for three specific checkpoints. |
| Vocal models | The [ViperX BS-RoFormer and Mel-Band RoFormer configurations](https://github.com/ZFTurbo/Music-Source-Separation-Training/blob/main/docs/pretrained_models.md) use checkpoints from [TRvlvr/model_repo](https://github.com/TRvlvr/model_repo/releases/tag/all_public_uvr_models). |
| Six-stem RoFormer | [BS-RoFormer SW six-stem checkpoint mirror](https://huggingface.co/koidn/BS-RoFormer-SW-6stem/tree/833a625f574bc9db538447bcc3a43c0d2f28bd70). The mirror lists the checkpoint license as unknown. |
| PyTorch and torchaudio 2.5.1 | [PyTorch source](https://github.com/pytorch/pytorch/tree/v2.5.1), [torchaudio source](https://github.com/pytorch/audio/tree/v2.5.1). The CUDA build includes the libraries supplied in the official Windows wheel. |
| Qt for Python and Qt 6.8.3 | [PySide source](https://code.qt.io/cgit/pyside/pyside-setup.git/tree/?h=v6.8.3), [Qt source packages](https://download.qt.io/archive/qt/6.8/6.8.3/submodules/). The Windows package uses dynamically loaded Qt libraries. The GNU LGPL v3 and GPL v3 texts are included under `licenses/qt`. |
| FFmpeg and ffprobe 8.0.1 | [Windows build](https://www.gyan.dev/ffmpeg/builds/), [corresponding FFmpeg source](https://github.com/FFmpeg/FFmpeg/tree/894da5ca7d). The build's license, revision and configuration are included under `_internal/licenses/ffmpeg`. |
| NumPy, SciPy, SoundFile and libsndfile | [NumPy](https://github.com/numpy/numpy), [SciPy](https://github.com/scipy/scipy), [SoundFile](https://github.com/bastibe/python-soundfile), [libsndfile](https://github.com/libsndfile/libsndfile) |
| Inno Setup | [Installer project](https://jrsoftware.org/isinfo.php) |

Installed Python package metadata and the licenses supplied with those packages are included in the Windows runtime. The app downloads the selected model weights on first use from the Demucs distribution, GitHub or Hugging Face. The following notice covers the RoFormer implementation code. Model weights are distributed separately by their respective publishers.

### RoFormer 6S weights

The installer does not contain this checkpoint. Selecting RoFormer 6S for a job downloads it from the mirror on first use. The [model card](https://huggingface.co/koidn/BS-RoFormer-SW-6stem#license) states that the upstream license is unknown and that the mirror grants no additional rights. Check the terms with the original author before use or redistribution. The code license below covers the implementation only.

설치 파일에는 RoFormer 6S 가중치가 포함되지 않습니다. 이 모델로 처음 분리할 때 미러에서 내려받습니다. [모델 안내](https://huggingface.co/koidn/BS-RoFormer-SW-6stem#license)에 따르면 원본 라이선스는 명시되지 않았으며 미러가 추가 권한을 부여하지 않습니다. 사용 또는 재배포 전에 원저작자에게 조건을 확인하세요. 아래 코드 라이선스는 구현 코드에만 적용됩니다.

## RoFormer code

MIT License

Copyright (c) 2023 Phil Wang

Copyright (c) 2024 Roman Solovyev (ZFTurbo)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
