# Windows アプリ (Electron 版)

0.4.18 まで配布していた Windows アプリです。0.4.19 からは [Tauri 版](../desktop-tauri/README.md) に替わりました。使い方とインストールは、Tauri 版の説明にあります。

このフォルダーは、次の 2 つのために残しています。

- 画面、音声、判断の JavaScript (`src/ui/`、`src/core/`、`src/main/` の一部) は、Tauri 版も使います。
- Tauri 版が安定するまで、Electron 版もビルドできるようにしておきます。

データは `%APPDATA%\hearthside` に保存します。消すときは、設定の「Windows と一緒に始める」をオフにして「終わる」を選び、展開したフォルダーと `%APPDATA%\hearthside` を消します。スタートメニューの「hearthside」は、Tauri 版も使うなら残します。

## ビルド

Windows 用の zip を Linux で作ります。Node 24 以上、git、`zip`、`unzip`、Python 3 が必要です。

```sh
cd clients/desktop
npm ci --ignore-scripts
npm test                                        # 中核部分の試験 (Electron もサーバーも不要)
node scripts/build.mjs --release --fetch        # 配布用の zip を ~/.cache/hearthside/desktop/ に作る (--out DIR で変更)
node scripts/build.mjs --fetch --house house.json   # 自分の環境の設定を入れた zip を作る (配布しない)
```

`--fetch` は、足りない材料を公式の配布元からダウンロードし (約 160 MB)、SHA-256 を照合します。付けなければ、ダウンロードはしません。材料は、Electron、[speech.cpp](https://github.com/nyosegawa/speech.cpp) の WebAssembly 版、speech.cpp 用に変換した [Silero VAD](https://github.com/snakers4/silero-vad) の 3 つです。URL と SHA-256 は `scripts/build.mjs` の `INPUTS` にあります。

`--release` は、配布できる zip だけを作ります。

- コミットしたファイルだけを入れます。`house.json` は入れません。同じコミットからは、同じ SHA-256 の zip ができます。
- 第三者のソフトウェアの一覧とライセンスの全文 (`licenses/`) を入れます。
- 再配布の条件を満たすと確かめられない `d3dcompiler_47.dll` (Microsoft) を外します。Chromium は、このファイルがないとき Windows に入っているものを読み込みます。
- `ffmpeg.dll` のソース (LGPL 2.1) を `ffmpeg-electron-<バージョン>-source.tar.gz` にまとめます。zip と同じリリースに付けてください。
- `scripts/public-check.sh --zip` で、秘密や個人の環境の情報が入っていないかを調べます。見つかったら zip を残しません。

Electron か speech.cpp のバージョンを変えるときは、`INPUTS`、`FFMPEG`、`licenses/` も合わせて直します。

`package.json` の `version` が、zip の名前 (`companion-<バージョン>-win-x64.zip`) とアプリのバージョンになります。exe と zip のファイル名は、互換性のために `companion` のままです。

### house.json

接続先の初期値、接続を許すホスト、この PC の部品などを決めるファイルです。ビルドのときに `--house` で渡すと、アプリに入ります (`build` は除く)。渡さなければ、https はどのホストにも、http は 127.0.0.1 だけに接続できます。既定値は `src/main/defaults.mjs` の 1 か所にまとめています。

この PC の部品は `parts` に書きます: `[{ "name": "サーバーの [parts] に書いた名前", "kind": "stt", "url": "http://127.0.0.1:<ポート>", "token_file": "~/.../part-stt.token" }]`。URL は 127.0.0.1 だけを使えます。

### 以前の名前からの引き継ぎ

- 前に配っていた 0.4.17 までのアプリの表示名は「コンパニオン」でした。起動すると、スタートメニューに「hearthside」のショートカットを作り、このアプリが作った「コンパニオン」のショートカットを消します。
- アプリの ID やデータのフォルダーを変えて配布していたときは、`house.json` の `app.before` に以前の値を書きます。初回の起動で 1 回だけ、設定とトークンをコピーします (`carried-over.json` ができたら、以後はコピーしません)。以前のフォルダーは消しません。

## 試験

- `npm test`: Electron を使わない単体試験と、API の仕様との照合。
- `xvfb-run -a npm run test:screen`: Linux の仮想画面で Electron を動かし、ダミーのサーバーにつないで画面を操作します。`npm ci --ignore-scripts` では Electron の実行ファイルが入らないので、先に `node node_modules/electron/install.js` を実行するか、`ELECTRON=<実行ファイル>` で渡します。

## 動作ログ (`hearthside.log`)

`%APPDATA%\hearthside` に、`hearthside.log` と 1 つ前の `hearthside.log.1` を作ります。128 KB を超えると入れ替えるので、合わせて 256 KB を超えません。

- 起動: バージョン、起動方法。`previous` に、前回が正常に終わったか (正常なら `exit`) を書きます。
- `alive`: 10 分ごとの動作記録 (メモリ使用量、ウィンドウの状態)。予告なく終了したとき、いつまで動いていたかが分かります。
- `link`: サーバーとの接続と切断、その理由。
- `pc-sound`: PC の再生音を取得できているか。
- `power`、`session-end`: Windows のロック、スリープ、終了。
- `uncaught-exception`、`render-process-gone` など: エラーとプロセスの異常終了。

トークン、話した言葉、返事は書きません。

## コードの構成

| 場所 | 役割 |
| --- | --- |
| `src/core/` | Electron に依存しない中核部分。`ears` (発話の切り出し)、`brain` (状態遷移)、`player` (音声の再生)、`voiced` (キー入力の音と声の区別)、`devices` (機器の選択)、`api` (サーバーとの通信)、`near` (この PC の部品)、`counts` (回数) |
| `src/ui/` | ウィンドウ。マイク、声の検出 (Silero VAD)、画面 |
| `src/main/` | トレイ、通知、ロックとスリープ、トークン、通信。`defaults.mjs` (既定値)、`house.mjs` (`house.json` の読み込み)、`carry.mjs` (以前のフォルダーからの引き継ぎ)、`startup.mjs` (自動起動とショートカット) |

サーバーとの通信は [contract/hearthside-api-v1.json](../../contract/hearthside-api-v1.json) の仕様に従います。

## セキュリティ

- ウィンドウが開くのは、アプリの中のファイルだけです。外部のページ、新しいウィンドウ、ダウンロードは拒否し、ウィンドウからの直接の通信もできません。
- ウィンドウでは Node の機能を使えません (contextIsolation、sandbox)。呼び出せるのは `preload.cjs` に書いた機能だけです。
- 許可する機器は、マイクとスピーカーの選択だけです。
- トークンは Windows の DPAPI (Electron の safeStorage) で暗号化し、その Windows アカウントだけが読めるようにします。暗号化できない PC では保存しません。
- 接続先は `house.json` で許可したものだけです (既定は https の URL と 127.0.0.1)。
- exe を Node として動かす機能、`NODE_OPTIONS`、`--inspect` は無効にしています (Electron の fuses)。
