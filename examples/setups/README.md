# 部品の配置の見本 (a〜d)

LLM、音声合成 (TTS)、音声認識 (STT) をどこで動かすかで分けた、`hearthside serve` の設定の見本です。

| ファイル | 配置 | LLM | 音声合成 | 音声認識 |
|---|---|---|---|---|
| `a-one-server.toml` | a: GPU のあるサーバー 1 台 | サーバー (llama-server、GPU) | サーバー (Irodori-TTS、GPU) | サーバー (speech.cpp、CPU) |
| `b-parts-elsewhere.toml` | b: 音声合成と音声認識を別のマシンに | サーバー | 別のマシンの `hearthside-part tts` (つながらなければ無音のダミー) | 別のマシンの `hearthside-part stt` |
| `c-ears-on-pc.toml`、`c-house.json` | c: 音声認識をアプリの PC に | サーバー | サーバー | アプリの PC の `hearthside-part stt` (つながらなければサーバー) |
| `d-all-in-one.toml` | d: GPU のないマシン 1 台でも | 同じマシン (llama-server) | 無音のダミー、または別のマシン | 同じマシン (speech.cpp、小さいモデル) |

`~/.config/hearthside/config.toml` に写して使います。`stt_exe`、`stt_model`、`irodori_checkpoint`、`irodori_env` の `~` は展開されないので、自分のホームディレクトリの絶対パスに書き換えてください。`profiles` は、`scripts/install.sh` でインストールしたなら `"profiles"` にします。

どれも 127.0.0.1 だけで待ち受けます。ほかのマシンから使うときは、前段に `tailscale serve` などを置きます。トークンは設定に書かず、ファイルのパスだけを書きます。

書き方は [docs/house-config.md](../../docs/house-config.md) の「部品の配置」、設定の全体は [docs/serve.md](../../docs/serve.md)、モデルの取得は [docs/models.md](../../docs/models.md) にあります。見本が読み込めることは `server/tests/test_setups.py` で確かめています。
