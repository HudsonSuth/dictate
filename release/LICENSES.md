# Licenses for the Dictate download

Dictate's own code is MIT. The download also includes other people's
software. This file says what is included and what was left out on purpose.

Audio is processed on your computer. The only network use is the speech-model
download that faster-whisper already does the first time you dictate, plus
whatever an external program does if you choose `--asr-cmd`. The launchers
set `HF_HUB_DISABLE_TELEMETRY=1` so that download does not send Hugging Face
telemetry.

## Included

| Piece | License |
| --- | --- |
| Dictate | MIT |
| CPython 3.11 from python-build-standalone | PSF License. The build also includes OpenSSL (Apache-2.0), which is linked into the `_ssl` module. Build scripts for the standalone distribution are MIT. GNU readline is not included. |
| pip, setuptools | MIT |
| numpy | BSD-3-Clause |
| OpenBLAS (inside the numpy wheel) | BSD-3-Clause |
| faster-whisper | MIT. Its audio loader is adjusted in this download so it does not import PyAV. |
| CTranslate2 | MIT. On Windows this download builds that version from source with the Ruy backend (Apache-2.0) and OpenMP turned off. Linux uses the official wheel relinked to the system OpenMP runtime. macOS uses the official wheel and Apple's Accelerate framework. |
| tokenizers, huggingface_hub, hf-xet | Apache-2.0 |
| onnxruntime | MIT. Third-party notices ship inside the package. |
| sounddevice | MIT |
| PortAudio | MIT. The Windows ASIO build is not included. |
| cffi and other pure-Python libraries pulled in by the packages above | MIT, BSD, Apache-2.0, or MPL-2.0. The exact list is `THIRD_PARTY_INVENTORY.txt` in the download. License texts are in each package's `dist-info` directory. |
| tqdm | MPL-2.0 AND MIT (required by faster-whisper) |
| pybind11 (Windows build only) | BSD-3-Clause. It is used to compile the CTranslate2 Python extension. |
| Microsoft Visual C++ runtime DLLs that the official CPython and numpy Windows builds already contain | Microsoft's Visual C++ redistributable license, which allows shipping those DLLs with an application. This is not an OSI license and it is not GPL, LGPL, AGPL, or SSPL. |

## Not included

These were left out because the license is not one this download is allowed to ship.

| Piece | Why it is not in the download |
| --- | --- |
| ffmpeg | Typical builds are GPL (when `--enable-gpl` is used) or LGPL. There is no permissively licensed ffmpeg binary to ship. WAV files are read by Python and resampled in-process when ffmpeg is not installed. If you already have ffmpeg on your PATH, Dictate uses it for WAV resampling, same as the developer install. |
| PyAV (`av`) | The Python package is BSD, but the wheels bundle FFmpeg libraries (`libavcodec`, `libavformat`, and the rest) under the LGPL or the GPL. The download uninstalls PyAV and passes audio samples to faster-whisper instead. |
| libgomp, libgfortran, libquadmath | GPL-3.0 with the GCC Runtime Library Exception. On Linux, numpy and CTranslate2 are relinked to the copies that come with your system. The launcher names the packages to install if they are missing. |
| Intel OpenMP (`libiomp5md.dll`) | Intel's proprietary runtime. The official Windows CTranslate2 wheel links it, so that wheel is replaced by the source build above. Renaming LLVM's OpenMP DLL did not provide the procedures that wheel imports. |
| NVIDIA cuDNN and CUDA libraries | NVIDIA's license. They are not required for CPU dictation and are not included. |
| ASIO PortAudio DLLs | The ASIO SDK is Steinberg's, not PortAudio's MIT license. Only the non-ASIO PortAudio library is included. |
| ALSA (`libasound`), PulseAudio, JACK | LGPL. Linux PortAudio is linked against your system's ALSA library and that library is not copied into the download. |

## System libraries the program uses but does not contain

On every operating system the program is linked against the C library and the
C++ standard library that come with the OS (on Linux, glibc and libstdc++).
Those are not copied into the download. macOS uses Apple's system frameworks,
including Accelerate, the same way.
