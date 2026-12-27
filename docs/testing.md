# 試験

部品やプログラムの間の食い違いは、単体試験だけでは見つかりません。そのため、単体試験、API の仕様との照合、結合試験、画面の試験に分けています。どれも GPU とモデルを使いません。

| 種類 | 確かめること | 場所 | 実行 |
|---|---|---|---|
| 単体 (サーバー) | ダミー部品を使い、会話エンジン、依頼 (CLI と監視プロセスを含む)、定型応答、設定、API、パッケージの中身を調べる | `server/tests/` | `make test-python` |
| 単体 (`hearthside serve`) | 設定ファイル、トークン (ハッシュだけを保存、権限 600)、役割ごとの権限、HTTP での会話 1 往復 | `server/tests/test_serve.py` | `make test-python` |
| 単体 (モデルの取得) | 取得リストの形式、取得前の確認、サイズと SHA-256 の検証、展開先の外に出る zip の拒否 (ダミーの配布元を使い、ネットワークには出ない) | `server/tests/test_models.py` | `make test-python` |
| 単体 (アプリ) | Windows アプリの中核部分。Electron もサーバーも使わない | `clients/desktop/test/*.test.mjs` | `make test-node` |
| API の仕様 | 仕様のファイルと、サーバーの API、アプリの呼び出しが一致するか。以前のバージョン (0.3.11) のアプリの呼び出しも調べる | `contract/hearthside-api-v1.json`、`server/tests/layers/test_contract.py`、`clients/desktop/test/contract.test.mjs` | `make test-contract` |
| 結合 | ダミー部品のサーバーに、アプリの中核部分を HTTP でつなぎ、仕様にある API をすべて呼ぶ | `server/tests/layers/test_through.py`、`clients/desktop/test/through-client.mjs` | `make test-through` |
| インストールと削除 | 試験用のホームディレクトリにインストールし、サーバーの応答と、削除後に利用者のデータ・モデル・設定が残ることを確かめる。パッケージを取得する | `server/tests/layers/test_install.py` | `make test-install` |
| Docker | 公開するポートが 127.0.0.1 だけか、イメージのバージョンの固定、root で動かないこと。`make test-docker` では、お試し構成をビルドして 1 往復の会話もする | `server/tests/layers/test_docker.py` | `make test-python`、`make test-docker` |
| 画面 | Linux の仮想画面 (xvfb) で Electron を動かし、設定などの操作を 1 つずつ行う。サーバーへの呼び出し、設定の保存、再起動後の読み込み、ログを調べる | `clients/desktop/test/screen/flow.mjs` (操作と確認。Tauri 版と共用)、`screen.mjs` | `make test-screen` (`xvfb-run` と Electron が必要。[clients/desktop/README.md](../clients/desktop/README.md)) |
| Windows アプリの Tauri 版 | 許可と判断の規則 (Rust)、Electron 版と同じ画面の試験、前のバージョンからの引き継ぎ、二重起動 | `clients/desktop-tauri/rules/`、`clients/desktop-tauri/test/` | GitHub Actions の `desktop-tauri` ([clients/desktop-tauri/README.md](../clients/desktop-tauri/README.md)) |
| 公開前の検査 | 公開してはいけない文字列やファイルがないか | `scripts/public-check.sh` | `make public-check` |

`make test` は、単体、API の仕様、結合、公開前の検査をまとめて実行します。マシンの負荷を抑えるときは `make NICE="nice -n 19" test` とします。

インストールした環境が動くかを手早く見るときは、試験一式ではなく `scripts/smoke-test.py` を使います ([AGENTS.md](../AGENTS.md))。

## API の仕様にあって、まだ実装していない API

仕様を先に書き、サーバーの実装が後になるときは、`test_contract.py` の `PENDING` に名前を書きます (いまは空です)。書かないと、仕様にあって実装のない API として試験が失敗します。

## 公開前の検査

`scripts/public-check.sh` は、次のものを探します。1 つでもあれば失敗します。

- 個人のホームディレクトリのパス、tailnet の名前とアドレス、メールアドレス (GitHub の noreply アドレスは除く)、トークンや鍵らしい文字列、ランダムに見える長い文字列、元の開発環境に固有の名前
- 画像・音声・モデルのファイル (拡張子で判断)
- 公開する Markdown の中の、存在しないファイルへのリンク (`doc:missing-link`)
- 環境変数 `PUBLIC_CHECK_EXTRA_FILE` で渡した、手元の禁止語の一覧 (人名や地名など。リポジトリには入れない)

結果に出すのは、ファイル名、行番号、規則の名前だけです (`-v` を付けると、該当行も出します。手元の禁止語の行は出しません)。`--history` を付けると、すべてのコミットのファイル、メッセージ、作者も調べます。

`scripts/public-branch.sh [--ref タグ]` は、指定した版のファイルから、履歴を含まない 1 コミットのブランチ `public/<版>` を手元に作ります。検査で何も見つからないときだけ作り、push はしません。公開しない文書は、`.gitattributes` に `export-ignore` と書いて外します。公開する文書がその名前を挙げていると、検査が `doc:not-exported` で失敗します。

`scripts/public-check.sh --zip アプリの.zip --known 元の配布物...` は、Windows アプリの zip の中身を同じ規則で調べます。プログラムの中の文字列 (UTF-8 と UTF-16)、ビルドしたマシンと利用者の名前も探します。`--known` で渡した公式の配布物と 1 バイトも違わないファイルは、調べません。リポジトリからビルドした `hearthside.exe` は、全体を調べます。別のマシンでビルドした zip では、そのマシンと利用者の名前を `--name` で渡します。GitHub Actions の `desktop-tauri` が、できた zip をこの方法で検査します (Electron 版では `clients/desktop/scripts/build.mjs --release` が検査まで行います)。

## GitHub Actions

`.github/workflows/ci.yml` が、main への push と pull request で動きます。GPU は使いません。

- **サーバー**: パッケージのインストール、単体、API の仕様、結合、インストールと削除、公開前の検査
- **Windows アプリ**: 単体、API の仕様、画面
- **Docker**: お試し構成のビルドと会話 1 往復

`.github/workflows/desktop-tauri.yml` は、Windows アプリの Tauri 版に関わる変更の push で動きます。Windows の job はコミットの説明に `[windows]` があるときだけ動きます。

実行時間は job ごとに 1 分単位で切り上げて数えられるので、細かい job には分けていません。

## 自動では確かめていないこと

| 内容 | 理由と確かめ方 |
|---|---|
| Windows の実機 (エコー除去、トレイ、DPAPI、自動起動) | CI では確かめられないので、バージョンごとに手作業で確かめる ([clients/desktop-tauri/CHECK.md](../clients/desktop-tauri/CHECK.md))。Linux の画面の試験は、トークンの暗号化に DPAPI を使わない |
| macOS でのサーバー | 未確認 |
| 会話の質 (`hearthside-talk-eval`) | GPU と LLM が必要なので CI では動かさない。評価用の会話は `examples/house/talk-eval/` にある |
