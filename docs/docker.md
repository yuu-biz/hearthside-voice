# Docker で動かす (docker/compose.yaml)

hearthside のサーバーと部品を Docker Compose で動かします。Docker を使わないときは [install.md](install.md) を見てください。

- どのポートも、ホストの `127.0.0.1` にだけ公開します。ほかのマシンから使うときは、前段に `tailscale serve` などのリバースプロキシを置きます。
- モデルはイメージに入っていません。ボリューム `models` に `hearthside models fetch` で取得します ([models.md](models.md))。
- イメージ (`docker/Dockerfile`、python:3.14-slim と ffmpeg) は、root ではないユーザーで動きます。秘密のファイル (`*.token`、`*.env`) と Git の履歴は、ビルドに渡しません (`.dockerignore`)。

## プロファイル

| `--profile` | 中身 | ポート |
|---|---|---|
| `fake` | お試し用。ダミーの LLM・音声認識・音声合成 (GPU もモデルも不要) | 127.0.0.1:8395 |
| `server` | サーバー (`hearthside serve`)。設定は `HEARTHSIDE_CONFIG_DIR` (既定 `~/.config/hearthside`) の `config.toml` | 127.0.0.1:8395 |
| `stt` | 音声認識の部品 (`hearthside-part stt`。speech.cpp と Haas) | 127.0.0.1:8401 |
| `llm` | LLM (llama.cpp の llama-server、CPU)。モデルはボリューム `models` の `llm/<LLM_MODEL>` | 127.0.0.1:8080 |
| `llm-gpu` | 同じ LLM を NVIDIA の GPU で動かす (NVIDIA Container Toolkit が必要) | 127.0.0.1:8080 |
| `models` | モデルを取得する (`run --rm models fetch ...`) | なし |

ホスト側のポートは、`HEARTHSIDE_PORT`、`STT_PORT`、`LLM_PORT` で変えられます。

音声合成 (Irodori-TTS) の Docker 構成はまだありません。別のマシンの `hearthside-part tts` を呼ぶか ([house-config.md](house-config.md) の「部品の配置」)、無音のダミーを使います。

## お試し

```sh
docker compose -f docker/compose.yaml --profile fake up -d --build
docker compose -f docker/compose.yaml --profile fake exec fake hearthside token add pc --private-voices --config /opt/hearthside/fake.toml
# 表示されたトークンで、Windows アプリか curl から http://127.0.0.1:8395 につなぐ
docker compose -f docker/compose.yaml --profile fake down
```

ホストに Python があれば、トークンを `~/hearthside.token` (権限 600) に保存して、`python3 scripts/smoke-test.py --url http://127.0.0.1:8395 --token-file ~/hearthside.token` で、会話の 1 往復まで確かめられます。

## サーバーと音声認識

```sh
mkdir -p ~/.config/hearthside
cp docker/server.example.toml ~/.config/hearthside/config.toml        # パスはコンテナの中のもの (/data、/models、/config)
cp -R examples/house/profiles ~/.config/hearthside/profiles
printf 'HEARTHSIDE_UID=%s\nHEARTHSIDE_GID=%s\n' "$(id -u)" "$(id -g)" > docker/.env   # 設定フォルダーの所有者で動かす
docker compose -f docker/compose.yaml run --rm models fetch speechcpp-cpu-linux stt-haas   # 内容を表示し、確認してから取得する
docker compose -f docker/compose.yaml --profile server up -d --build
docker compose -f docker/compose.yaml --profile server exec server hearthside token add pc --private-voices --config /config/config.toml
```

LLM のつなぎ先は、`config.toml` の `[llm] url` に書きます。見本の `http://llm:8080` は、この Compose の `llm` か `llm-gpu` を指します。ほかの LLM サーバーを使うときは、コンテナの中から届く URL にします (コンテナの中の 127.0.0.1 は、ホストを指しません)。`llm` は、GGUF のモデルをボリューム `models` の `llm/model.gguf` (名前は `LLM_MODEL` で変更) に置いてから、`--profile llm up -d` で起動します。LLM のモデルを取得するコマンドはありません。

音声認識を別のコンテナで動かすときは、サーバーと音声認識の間で使うトークンを作ってから `stt` を起動します。

```sh
(umask 077; openssl rand -hex 32 > ~/.config/hearthside/part-stt.token)   # 権限 600。中身は表示しない
docker compose -f docker/compose.yaml --profile stt up -d --build
```

サーバーからこの `stt` を呼ぶときは、`[parts]` に `engine = "http"` の音声認識を書きます ([house-config.md](house-config.md) の「音声合成と音声認識を別のマシンに置く」)。

`STT_MODEL` (既定は Q8_0。`stt-haas-small` なら `Haas-616M-ja-dialogue-v1.0-Q4_K.gguf`)、`STT_THREADS`、`STT_PORT` で変えられます。

## 消す

```sh
docker compose -f docker/compose.yaml --profile server --profile stt down         # コンテナとネットワーク。ボリュームの home と models は残る
docker compose -f docker/compose.yaml --profile server --profile stt down --volumes # 利用者のデータとモデルも消す (先にバックアップを取る)
```

## 試験

`server/tests/layers/test_docker.py` は、通常の試験でも毎回 Compose の設定を調べます。公開するポートが 127.0.0.1 だけか、イメージのバージョンを固定しているか、モデルと設定が読み取り専用か、root 以外で動くか、秘密が書かれていないかを見ます。`HEARTHSIDE_TEST_DOCKER=1` のときは、お試し用のイメージをビルドして起動し、トークンを作り、ダミーの LLM の返事を受け取り、`down` の後にボリュームが残ることも確かめます (`make test-docker`。CI では毎回)。

## Windows の PC での音声認識

Docker Desktop で音声認識を動かす構成は用意していません。Windows のフォルダーをコンテナに付けると、トークンのファイルを本人だけが読めるか (権限 600) を確かめられないためです。アプリの PC で音声認識をするときは、`hearthside-part stt` をその PC で直接動かします ([house-config.md](house-config.md) の「アプリの PC で動かす部品」)。
