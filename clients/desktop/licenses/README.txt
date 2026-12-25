THIRD-PARTY SOFTWARE IN THIS PACKAGE / この配布物に入っている第三者のソフトウェア

hearthside itself: MIT License (LICENSE.txt in this folder). The programs below keep their own licenses.
hearthside 本体は MIT License です (このフォルダーの LICENSE.txt)。下のソフトウェアは、それぞれのライセンスに従います。

1. Electron 45.7.0 (companion.exe, *.pak, *.bin, icudtl.dat, electron_wer.dll, locales/)
   MIT License: ../LICENSE-electron.txt
   Source: https://github.com/electron/electron/tree/v45.7.0
   companion.exe is electron.exe of the official release with its name, version, icon and fuses changed. The signature is not kept.
   d3dcompiler_47.dll of the official release (Microsoft) is left out; Windows has its own.
   Electron contains Chromium 156.0.8078.129, Node.js and many other programs. Their licenses, all in full: ../LICENSES.chromium.html
   Source of Chromium: https://chromium.googlesource.com/chromium/src/+/refs/tags/156.0.8078.129
   Parts of Chromium (for example parts of Blink/WebKit) are under the GNU LGPL; the changes Electron makes are in
   https://github.com/electron/electron/tree/v45.7.0/patches

2. FFmpeg (ffmpeg.dll, as built by Electron, unchanged)
   This package uses libraries from the FFmpeg project (https://ffmpeg.org/) under the GNU LGPL version 2.1 or later:
   ffmpeg-LGPL-2.1.txt
   Source: chromium/third_party/ffmpeg at 9db86ce5b5b454dfc96c435f9f0723012980c37f with Electron's patches,
   in the file ffmpeg-electron-45.7.0-source.tar.gz of the same release as this package, and at
   https://chromium.googlesource.com/chromium/third_party/ffmpeg/+/9db86ce5b5b454dfc96c435f9f0723012980c37f
   https://github.com/electron/electron/tree/v45.7.0/patches/ffmpeg
   You may replace ffmpeg.dll with your own build of it. This software is based in part on the work of the Independent JPEG Group.

3. dxcompiler.dll (DirectX Shader Compiler, built by Chromium): University of Illinois/NCSA. In ../LICENSES.chromium.html
4. vk_swiftshader.dll, vk_swiftshader_icd.json (SwiftShader): Apache License 2.0. In ../LICENSES.chromium.html
5. vulkan-1.dll (Vulkan Loader): Apache License 2.0. In ../LICENSES.chromium.html

6. speech.cpp 0.11.2, WebAssembly build (resources/app/src/ui/vad/speech.mjs, libspeech.js, libspeech.wasm)
   MIT License: speech.cpp.txt
   Source: https://github.com/nyosegawa/speech.cpp/tree/v0.11.2
   Compiled into it:
     ggml                  MIT: ggml.txt (YaRN, in ggml: MIT: yarn.txt)
     Emscripten 7.0.0      MIT or University of Illinois/NCSA: emscripten.txt
     musl                  MIT: musl.txt
     LLVM runtime parts    Apache License 2.0 with LLVM Exceptions: llvm-*.txt
     dlmalloc (Doug Lea)   public domain (CC0 1.0)

7. Silero VAD v6.2, converted for speech.cpp (resources/app/src/ui/vad/silero-vad.gguf)
   MIT License: silero-vad.txt
   Source: https://github.com/snakers4/silero-vad , https://huggingface.co/sakasegawa/silero-vad-GGUF
