# インストールと削除 (スクリプト)

hearthside を、自分のホームディレクトリの中の 1 つのフォルダーに入れます (Linux、macOS)。sudo は使わず、OS の共通の場所には書き込みません。Docker を使うときは [docker.md](docker.md) を見てください。macOS での動作は未確認です。

## インストール

```sh
scripts/install.sh                      # サーバー一式。~/.local/share/hearthside と ~/.config/hearthside
scripts/install.sh --part stt           # 音声認識の部品だけ (hearthside-part stt。アプリの PC や別のマシンに置く)
scripts/install.sh --models "speechcpp-cpu-linux stt-haas"   # モデルも取得する (内容を表示して確認してから)
```

Python 3.14 以上が必要です。OS の Python が古いときは、python.org や pyenv、uv などで 3.14 を用意し、`PYTHON=<その python> scripts/install.sh` のように指定します。サーバーには ffmpeg も必要です。依存する Python パッケージは PyPI から取得します。インストール後の大きさは約 40 MB です。

| 場所 | 中身 |
|---|---|
| `<prefix>/app` | Python の仮想環境 (hearthside と依存パッケージ)。再インストールのときは、`install.sh` が新しい環境を作り終えてから入れ替える |
| `<prefix>/bin` | コマンド (`hearthside`、`hearthside-part`、`hearthside-errands` など)。PATH に足して使う |
| `<prefix>/models` | モデルと実行ファイル (`hearthside models`、[models.md](models.md)) |
| `<prefix>` のそのほか | 利用者のデータ (会話、要約、依頼、トークン)。場所は設定の `[server] data` で変えられる |
| `<config>/config.toml` | 設定。ないときだけ見本を置き、あれば変更しない |
| `<config>/profiles/` | キャラクターのファイル。ないときだけ、既定の `luna/` と見本の `sora/` を置く |
| `<config>/part-stt.token` | 音声認識の部品のトークン (`--part stt` のとき。権限 600。中身は表示しない) |

`<prefix>` の既定は `~/.local/share/hearthside` (`--prefix` で変更)、`<config>` の既定は `~/.config/hearthside` (`--config` で変更) です。どちらも、本人だけが開ける権限 (700) で作ります。

待ち受けは 127.0.0.1 だけです (サーバー 8395、音声認識の部品 8401)。同じ PC から使うなら、追加の設定は不要です。別のマシンから使うときは、前段に HTTPS のリバースプロキシ (Caddy、nginx、`tailscale serve` など) を置き、トークンで接続します。Tailscale は必須ではありません。設定例は [serve.md](serve.md) の「別のマシンから接続する」にあります。

インストールした後は、まず `config.toml` に LLM・音声認識・音声合成の設定を書き ([serve.md](serve.md))、次の順に進めます。

```sh
export PATH="$HOME/.local/share/hearthside/bin:$PATH"
~/.local/share/hearthside/app/bin/python scripts/smoke-test.py   # ダミー部品で動作を確かめる (設定とデータには触れない)
hearthside check                      # 設定を読めるか (サーバーは起動しない)
hearthside token add pc --private-voices   # Windows アプリのトークン。表示は 1 回だけ
hearthside token add me --role owner       # 管理画面のトークン
hearthside serve
```

OS の起動時に自動で始める設定は同梱していません。

## 削除

```sh
scripts/uninstall.sh                  # 仮想環境、コマンド、一時ファイルだけ。利用者のデータ、モデル、設定は残す
scripts/uninstall.sh --purge-models   # モデルも消す (確認あり。--yes で確認を省く)
scripts/uninstall.sh --purge-all      # 全部消す (消える場所と大きさを表示し、「全部消す」と入力したときだけ)
```

最後に、消したものと、残った場所とその大きさを表示します。`--purge-all` は `--yes` があっても確認します。残したいもの (会話、トークン、設定) があれば、先に `<prefix>` と `<config>` をコピーしてください。

## 試験

`server/tests/layers/test_install.py` は、試験用のホームディレクトリにインストールし、サーバーが起動して応答するか、削除した後に利用者のデータ・モデル・設定が残るか、確認なしに全部消えることがないかを調べます。パッケージを取得するので、`HEARTHSIDE_TEST_INSTALL=1` のときだけ動きます (`make test-install`。CI では毎回)。
