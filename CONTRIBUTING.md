# 参加のしかた (Contributing)

English summary follows the Japanese text.

## はじめに

hearthside は、OpenAI 互換の LLM に日本語の音声入力と音声出力を付ける、サーバーと Windows アプリです。内部の構成は [docs/architecture.md](docs/architecture.md)、差し替え用のインターフェースは [docs/plugins.md](docs/plugins.md)、API の仕様は [contract/README.md](contract/README.md)、コードに出てくる名前は [docs/glossary.md](docs/glossary.md) にあります。[README.md](README.md) の「やらないこと」にあたる変更 (エージェントの内蔵、モデルの同梱、危ない操作を音声だけで進めることなど) は受け付けません。

## 準備

Python 3.14 以上、Node 24 以上、ffmpeg が必要です。GPU とモデルは不要です。

```sh
make setup          # .venv と依存パッケージを、このフォルダーの中に入れる
make fake-server    # ダミーの LLM・音声認識・音声合成でサーバーを起動する (127.0.0.1)
```

## 試験

変更には試験を付けてください。試験の種類は [docs/testing.md](docs/testing.md) にあります。

```sh
make test                   # Python の単体、アプリの中核部分、API の仕様、結合試験、公開前の検査
make NICE="nice -n 19" test # マシンの負荷を抑えたいとき
make test-install           # インストールと削除 (パッケージを数 MB 取得する)
make test-docker            # Docker のお試し構成 (イメージをビルドする)
make test-screen            # Windows アプリの画面 (xvfb と Electron が必要)
```

- API を追加・変更するときは、`contract/hearthside-api-v1.json` も直します。結合試験 (`clients/desktop/test/through-client.mjs`) は、仕様にあるすべての API を呼ぶ必要があります。
- 会話エンジンのファイル (`server/hearthside/companion/`) は、1 つ 600 行までにします。
- 試験と文書には、架空の名前とアドレスを使います (`ソラ`、`home.example.net`、`192.0.2.x`、`chat-model`)。

## 公開前の検査

`scripts/public-check.sh` は、個人のホームディレクトリのパス、プライベートネットワークの名前とアドレス、メールアドレス、トークンや鍵らしい文字列、画像・音声・モデルのファイルを探します。1 つでもあれば失敗します (CI でも実行します)。秘密ではない長い文字列には、その行に `public-check: not-secret` と書きます。

## 送り方

- 1 つの変更を 1 つの pull request にし、何をなぜ変えたかと、実行した試験を書きます。
- バージョンを上げるのはメンテナーです (README、`server/hearthside/__init__.py`、アプリの `package.json`)。
- 文書は日本語で書きます。コードの名前とコメントは英語でもかまいません。

---

## English summary

hearthside is a server and a Windows app that add Japanese speech input and output to an OpenAI-compatible LLM. See the architecture in `docs/architecture.md`, the interfaces in `docs/plugins.md`, the API contract in `contract/README.md` and the names used in the code in `docs/glossary.md`. Changes that fall under "What it does not do" in the README (a built-in agent, bundled models, risky actions by voice alone) are not accepted.

- Setup: Python 3.14+, Node 24+, ffmpeg; `make setup`, `make fake-server` (no GPU, no model).
- Tests: add tests with each change; `make test` runs the unit, contract, integration and public-check layers (`docs/testing.md`). When you add or change an API path, update `contract/hearthside-api-v1.json` and call it from `clients/desktop/test/through-client.mjs`.
- `scripts/public-check.sh` must find nothing: home folders, private network names and addresses, e-mail addresses, token and key shapes, pictures, sounds and models. Mark a known non-secret line with `public-check: not-secret`.
- One change per pull request, with what, why and the tests you ran. The maintainer bumps versions. Documents are in Japanese; code identifiers and comments may be English.
