# 第三方许可说明 / Third-party notices

本项目自己的代码使用 [MIT 许可证](LICENSE)。下列组件和模型属于各自的作者，使用各自的许可证。

The project's own code is under the [MIT License](LICENSE). The components and models below belong to their authors and keep their own licenses.

## 语音模型 / Speech models

| 模型 / Model | 用途 / Use | 许可证 / License |
| --- | --- | --- |
| [SenseVoice Small](https://github.com/FunAudioLLM/SenseVoice), FunAudioLLM / Alibaba Group | 中文识别 | [FunASR Model License 1.1](https://github.com/modelscope/FunASR/blob/main/MODEL_LICENSE) |
| [parakeet-tdt_ctc-0.6b-ja](https://huggingface.co/nvidia/parakeet-tdt_ctc-0.6b-ja), NVIDIA | 日文识别 | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| [Silero VAD](https://github.com/snakers4/silero-vad), Silero Team | 判断有没有人说话 | MIT |

SenseVoice 和 Parakeet 不包含在本仓库和安装包里。客户端首次使用时，从 [sherpa-onnx 的发布页](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models)下载由 sherpa-onnx 项目转换并量化为 int8 ONNX 格式的版本。使用或再分发这些模型时，请遵守它们的许可证，包括注明来源和作者。

SenseVoice and Parakeet are not included in this repository or its releases. The client downloads int8 ONNX conversions made by the sherpa-onnx project. If you use or redistribute the models, follow their licenses, including attribution.

## 客户端安装包里的组件 / Components in the client package

| 组件 / Component | 许可证 / License |
| --- | --- |
| [Python](https://www.python.org/) 3.12 | PSF License |
| [Tcl/Tk](https://www.tcl-lang.org/) | Tcl/Tk License |
| [OpenSSL](https://www.openssl.org/) 3 | Apache 2.0 |
| [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | Apache 2.0 |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime) | MIT |
| [NumPy](https://numpy.org/) | BSD 3-Clause |
| [OpenBLAS](https://github.com/OpenMathLib/OpenBLAS), 随 NumPy 提供 | BSD 3-Clause，其中 libgfortran 为 GPL 3.0 + GCC Runtime Library Exception |
| [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter) | MIT |
| [darkdetect](https://github.com/albertosottile/darkdetect) | BSD 3-Clause |
| [Pillow](https://python-pillow.org/) | MIT-CMU |
| [sounddevice](https://github.com/spatialaudio/python-sounddevice) | MIT |
| [PortAudio](https://www.portaudio.com/) | MIT |
| [cffi](https://github.com/python-cffi/cffi) | MIT-0 |
| [pycparser](https://github.com/eliben/pycparser) | BSD 3-Clause |
| [packaging](https://github.com/pypa/packaging) | Apache 2.0 / BSD 2-Clause |

各组件的许可证全文在安装包的 `python/LICENSE.txt` 和 `python/Lib/site-packages/*.dist-info/` 里。下面是没有随组件附带的许可证全文。

License texts ship in the package under `python/LICENSE.txt` and `python/Lib/site-packages/*.dist-info/`. The texts that do not ship with their component follow.

### ONNX Runtime

```
MIT License

Copyright (c) Microsoft Corporation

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
```

### Silero VAD

```
MIT License

Copyright (c) 2020-present Silero Team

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
```

### PortAudio

```
PortAudio Portable Real-Time Audio Library
PortAudio API Header File
Latest version available at: http://www.portaudio.com

Copyright (c) 1999-2006 Ross Bencina and Phil Burk

Permission is hereby granted, free of charge, to any person obtaining
a copy of this software and associated documentation files
(the "Software"), to deal in the Software without restriction,
including without limitation the rights to use, copy, modify, merge,
publish, distribute, sublicense, and/or sell copies of the Software,
and to permit persons to whom the Software is furnished to do so,
subject to the following conditions:

The above copyright notice and this permission notice shall be
included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.
IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR
ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF
CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION
WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```
