# モデルの取得 (hearthside models)

hearthside はモデルを同梱しません ([NOTICE](../NOTICE))。使う人が配布元から取得します。`hearthside models` は、取得リスト (`server/hearthside/models.toml`) にあるファイルの内容を表示し、了承を得てから取得し、サイズと SHA-256 を確かめてから保存します。取得したものを、このコマンドが実行することはありません。

```sh
hearthside models list                         # リストにあるものと、取得済みか (--check で SHA-256 も確かめる)
hearthside models fetch stt-haas               # URL、サイズ、保存先、ライセンスを表示し、y と答えたときだけ取得する
hearthside models remove stt-haas              # 消す (保存先のフォルダーは残す)
```

保存先は `--dir` で指定します。指定がなければ環境変数 `HEARTHSIDE_MODELS`、それもなければ `~/.local/share/hearthside/models` です (`scripts/install.sh` で入れたコマンドは `<prefix>/models` を使います)。

## 取得できるもの

| 名前 | 用途 | サイズ | 配布元のライセンス | 中身 |
|---|---|---|---|---|
| `speechcpp-cpu-linux` | 音声認識 | 6.8 MB | MIT | speech.cpp 0.18.1 の Linux x64 CPU 版 (実行ファイル。zip を展開する) |
| `speechcpp-vulkan-windows` | 音声認識 | 20.1 MB | MIT | speech.cpp 0.18.1 の Windows x64 Vulkan 版 (アプリの PC で動かすとき) |
| `stt-haas` | 音声認識 | 626 MB | Apache-2.0 | Haas-ja v1.0 dialogue 616M、Q8_0 の GGUF |
| `stt-haas-small` | 音声認識 | 336 MB | Apache-2.0 | 同じモデルの Q4_K (アプリの PC の CPU 向け) |
| `tts-irodori` | 音声合成 | 4.8 GB | MIT | Irodori-TTS v5 Small と、音声コーデック Semantic-DACVAE-Japanese-32dim (Hugging Face のキャッシュと同じ形で保存する) |

どれも、配布元のコミットかバージョンを固定しています。新しくするときは、`models.toml` の URL、サイズ、SHA-256 を書き換えます。ライセンスは配布元の表示を書き写したものです。使う前に配布元で確かめてください。

音声合成の Irodori-TTS を動かすには、モデルのほかに、Irodori-TTS のコードとその Python 環境 (PyTorch など) が必要です。GPU の種類によって入れるものが変わるため、このコマンドでは取得しません。

## 取得した後

`fetch` は、最後に設定へ書く値を表示します。表示されたとおりに `config.toml` へ書いてください。この 3 つの値では `~` を使えないので、パスは表示された絶対パスのまま書きます。`stt-haas` と `speechcpp-cpu-linux` なら、`[companion]` に次のように書きます。

```toml
stt_exe = "<ホームディレクトリ>/.local/share/hearthside/models/speechcpp-0.18.1-linux-x64-cpu/speech"
stt_model = "<ホームディレクトリ>/.local/share/hearthside/models/haas/Haas-616M-ja-dialogue-v1.0-Q8_0.gguf"
stt_hint_as = "keywords"
```

### Irodori-TTS を使う

1. [Irodori-TTS](https://github.com/Aratako/Irodori-TTS) を取得し、その README に従って、取得したフォルダーの中の `.venv` に Python 環境を作ります。GPU に合う PyTorch が要ります。動作を確かめたのは、コミット `671c62b` (2026-12-10) です。新しい版で動かないときは、このコミットに合わせてください。
2. `hearthside models fetch tts-irodori` でモデルを取得します (4.8 GB)。
3. `[voice]` に、取得したフォルダーの場所と、2 で表示された値を書きます。`worker` は書きません。

```toml
[voice]
irodori_repo = "~/Irodori-TTS"                    # この中の .venv/bin/python で同梱のワーカーを動かす
irodori_checkpoint = "<表示された値>"
irodori_env = { HF_HOME = "<表示された値>", HF_HUB_OFFLINE = "1" }
```

声の波形を作る部分 (音声コーデック) は、既定では CPU で動きます。GPU のメモリに余裕があるなら、GPU で動かすと返事の音声が早く届き、CPU を音声認識に回せます。

```toml
[companion]
tts_codec_device = "cuda"                         # 既定は "cpu"
```

| `tts_codec_device` | 音声合成が使う GPU のメモリ | 最初の音声が届くまで |
|---|---|---|
| `"cpu"` | 約 4.9 GB | 8.5〜13.2 秒 |
| `"cuda"` | 約 5.8 GB | 5.5〜8.9 秒 |

RTX 4070 Ti (12 GB) 1 枚で、LLM の一部を CPU で動かしながら、短い会話を 1 回ずつ測った例です。ほかの処理も CPU を使っていたので、空いているマシンではもっと短くなるはずです。モデルを読み込む最初の返事は除いています。メモリは文の長さなどで増えるので、表の値より 1 GB 以上の余裕を見てください。LLM も同じ GPU で動かすときは、その分も要ります。

## 安全のためにしていること

- 取得の前に、URL、サイズ、保存先、配布元、ライセンスを全部表示し、`y` と答えたときだけ進みます。`--yes` は確認を省きますが、内容は表示します。
- `<パス>.part` に書き込み、取得リストに書かれたサイズを超えたら止めます。終わったらサイズと SHA-256 を取得リストと比べ、合ったときだけ本来の名前に変えます。合わなければ `.part` を消して止まります。
- 取得済みで SHA-256 が合うファイルは、取得し直しません。
- zip は、中のファイルが展開先のフォルダーの外に出ないことを確かめながら展開します。
- リストに書けるのは、保存先の中の相対パスと https の URL だけです (`..` や絶対パスがあれば、リストを読む時点で止まります)。
