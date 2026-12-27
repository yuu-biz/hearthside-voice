THIRD-PARTY SOFTWARE IN THIS PACKAGE / この配布物に入っている第三者のソフトウェア

hearthside itself: MIT License (LICENSE.txt in this folder). The programs below keep their own licenses.
hearthside 本体は MIT License です (このフォルダーの LICENSE.txt)。下のソフトウェアは、それぞれのライセンスに従います。
All of them are inside hearthside.exe. / どれも hearthside.exe の中に入っています。

1. Rust crates (Tauri 2.13.1 and others): the list and every license in full: rust-crates.txt
   MPL-2.0 (cssparser, cssparser-macros, dtoa-short, option-ext, selectors): used unchanged. The source of each is at the URL in the list
   and at https://crates.io/ (MPL-2.0 のソースは、一覧の URL と https://crates.io/ にあります。変更していません)

2. The Rust standard library: MIT OR Apache-2.0: rust-std.txt
   Source: https://github.com/rust-lang/rust

3. WebView2Loader (Microsoft, linked in through webview2-com-sys): webview2-loader.txt
   The WebView2 Runtime itself is not in this package: Windows has its own.
   WebView2 ランタイムは入っていません。Windows に入っているものを使います。

4. speech.cpp 0.11.2, WebAssembly build
   MIT License: speech.cpp.txt
   Source: https://github.com/nyosegawa/speech.cpp/tree/v0.11.2
   Compiled into it:
     ggml                  MIT: ggml.txt (YaRN, in ggml: MIT: yarn.txt)
     Emscripten 7.0.0      MIT or University of Illinois/NCSA: emscripten.txt
     musl                  MIT: musl.txt
     LLVM runtime parts    Apache License 2.0 with LLVM Exceptions: llvm-*.txt
     dlmalloc (Doug Lea)   public domain (CC0 1.0)

5. Silero VAD v6.2, converted for speech.cpp
   MIT License: silero-vad.txt
   Source: https://github.com/snakers4/silero-vad
