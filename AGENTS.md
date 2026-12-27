# AI エージェント向けの手順

「このリポジトリを入れて」と頼まれたときは、上から順に進めてください。hearthside そのものを直すときは、最後の「作り替える」と [CONTRIBUTING.md](CONTRIBUTING.md) を読んでください。

hearthside は、OpenAI 互換の LLM に日本語の音声入力と音声出力を付けるサーバーと Windows アプリです。LLM サーバーとモデルは含みません。コードに出てくる `companion` は会話エンジン、`house` は利用者の環境のことです ([docs/glossary.md](docs/glossary.md))。

## 守ること

**先に利用者へ聞いてから行うこと:**

- モデルやコンテナイメージなど、大きなファイルの取得。名前、サイズ、ライセンス、保存先を示して聞く。
- `sudo` が要る操作、OS へのパッケージの追加 (ffmpeg、Python など)。
- 自動起動や常駐の設定 (systemd など)、ファイアウォール、VPN の設定。
- 動いている LLM サーバーの停止や設定変更、GPU を使う処理の開始。
- 既存の `~/.config/hearthside` と `~/.local/share/hearthside` の変更や削除。

**しないこと:**

- インターネットに公開しない。待ち受けは 127.0.0.1 のままにする。`allow_remote = true` にしない (Docker 用の見本の設定は、コンテナの中だけなので例外)。
- トークンを画面、ログ、コミット、報告に出さない。作るときは、下の例のように権限 600 のファイルへ直接書く。
- 送信・購入・削除などの前に画面で確認する仕組みを外さない。この確認にアプリから「はい」と答えられる権限 (`hearthside token add` の `--answers`) は、利用者が自分の端末用に望んだときだけ付ける。
- 使用中のポートを空けるために、ほかのプログラムを止めない。別のポートを使う。

## 1. 環境を調べる

```sh
uname -sm; python3 --version; node --version; ffmpeg -version | head -1; docker --version
nvidia-smi --query-gpu=name,memory.total,memory.free --format=csv    # NVIDIA の GPU と空きメモリ
free -h; df -h ~                                                     # メモリとディスク (macOS は vm_stat)
ss -ltn                                                              # 使用中のポート (macOS は lsof -iTCP -sTCP:LISTEN)
for p in 8080 11434 1234 8000; do echo "$p: $(curl -s -m 2 http://127.0.0.1:$p/v1/models | head -c 300)"; done   # 動いている LLM サーバー
ls -d ~/.config/hearthside ~/.local/share/hearthside                 # 前に入れたもの
```

コマンドがないというエラーは「入っていない」と読みます。最後の行で見つかったら、上書きせず、どうするかを利用者に聞きます。

## 2. 入れ方を選ぶ

| 環境 | 入れ方 |
|---|---|
| Python 3.14 以上と ffmpeg がある (Linux、macOS) | `scripts/install.sh` (下の 3)。sudo は不要 |
| Python が古い、または ffmpeg がない。Docker は使える | Docker ([docs/docker.md](docs/docker.md))。Python を足すほうを利用者が望むなら、`PYTHON=<3.14 の python> scripts/install.sh` |
| Windows だけ | サーバーは Windows では未確認。WSL2 か別の Linux マシンに入れてよいかを聞く |

macOS でのサーバーの動作は未確認です。また、音声認識の実行ファイルを `hearthside models fetch` で取得できるのは、Linux x64 用と Windows x64 用だけです。

部品ごとの選び方は次のとおりです。決められないときは、ダミーのままで先へ進み、足りないものを利用者に伝えます。

- **LLM**: 1 で見つかった OpenAI 互換サーバーを使う。なければ、用意するかを聞く。API キーが必要なサーバーには、いまのところつなげない。
- **音声認識**: CPU で動く。x64 の Linux なら `speechcpp-cpu-linux` (6.8 MB) と `stt-haas` (626 MB)。メモリが少ないなら `stt-haas-small` (336 MB)。
- **音声合成**: 同梱の Irodori-TTS 用ワーカーは GPU (LLM の分とは別に、空きメモリ 6 GB 以上が目安) とモデル 4.8 GB と、別に作る Python 環境が要る。GPU の空きを見て聞く。なければ無音のダミーにする。

音声で会話するには Windows アプリも要ります。サーバーの確認が済んだら、下の「Windows アプリを入れる」へ進みます。

## 3. 入れて、ダミー部品で確かめる

```sh
scripts/install.sh                                   # ~/.local/share/hearthside と ~/.config/hearthside に入る
~/.local/share/hearthside/app/bin/python scripts/smoke-test.py
```

`OK` が 7 行と「全部通りました」が出て、終了コードが 0 なら、プログラムは動いています。この試験は空きポート 2 つと一時フォルダーを使い、設定とデータには触れません。使ってよいポートが決まっているときは `--ports 18395,18396` のように指定します。ここまではモデルも GPU も要りません。

## 4. 設定を書く

`~/.config/hearthside/config.toml` を編集します。見本のコメントに従い、次を決めます。

| 設定 | 決め方 |
|---|---|
| `[server] listen` | 既定は `127.0.0.1:8395`。使用中なら別のポートにする |
| `[llm] url` | LLM サーバーの URL。`/v1` は付けない |
| `[llm] load_timeout_seconds` | 既定は `30`。最初のリクエストでモデルを読み込むサーバー (Ollama など) で、読み込みに 30 秒以上かかるなら延ばす |
| `[companion] model` | `/v1/models` の返事にある `id` |
| `[companion] prime`、`first_alone` | `false` のままにする。返事を速くする設定で、対応するサーバーが限られる ([README.md](README.md) の「LLM のつなぎ方」) |
| `[companion] stt_exe`、`stt_model`、`stt_hint_as` | `hearthside models fetch` が最後に表示する値 |
| `[voice]` | GPU がなければ `worker = ["{python}", "-m", "hearthside.testing.fake_companion_tts"]` (無音)。Irodori-TTS を使うなら [docs/models.md](docs/models.md) の手順で書く |
| `[ears]` | 音声認識のモデルを入れないなら `worker = ["{python}", "-m", "hearthside.testing.fake_stt_worker"]` (決まった文を返すダミー) |
| `[companion] worker` | 上の 2 つの `worker` (音声のプログラム) とは別の設定で、値は `true` か `false`。依頼を実行する外部エージェントをつながないなら `false`。`true` のままだと、実行する相手がいないのに、会話で依頼を引き受けてしまう |

LLM サーバーがまだないときは、`~/.local/share/hearthside/app/bin/python -m hearthside.testing.fake_head --listen 127.0.0.1:18080` で決まった文を返すダミーを起動し、`[llm] url` をそこに向ければ、5 の確認まで進めます。

モデルは、利用者の了承を得てから次のように取得します (`--yes` は、確認の質問を省くオプション)。

```sh
export PATH="$HOME/.local/share/hearthside/bin:$PATH"
hearthside models list                                           # 名前、サイズ、ライセンス
hearthside models fetch --yes speechcpp-cpu-linux stt-haas       # 了承を得た後で
```

## 5. 本番の設定で確かめる

```sh
export PATH="$HOME/.local/share/hearthside/bin:$PATH"
hearthside check                                                 # 「ok: 127.0.0.1:8395, data ..., character ルナ」
(umask 077; hearthside token add pc --private-voices > ~/.config/hearthside/pc.token)   # --private-voices は返事の音声を受け取る権限
hearthside serve                                                 # 別の端末かバックグラウンドで。Ctrl-C か SIGTERM で止まる
~/.local/share/hearthside/app/bin/python scripts/smoke-test.py --url http://127.0.0.1:8395 --token-file ~/.config/hearthside/pc.token
```

`check` が見るのは設定の形だけで、LLM や音声の部品にはつなぎません。最後のコマンドが、実際に LLM へ 1 回話しかけます。日本語の録音があれば `--wav 録音.wav` を足すと、音声認識も確かめられます。

管理画面はブラウザーの `http://127.0.0.1:8395/` です。`(umask 077; hearthside token add me --role owner > ~/.config/hearthside/owner.token)` で作ったトークンで入ります。

## 6. Windows アプリを入れる

アプリは Windows (x64) で動きます。インストーラーと署名はありません。手元で操作できるのがサーバーのマシンだけなら、下の手順を利用者に伝えます。

1. 利用者に、ダウンロードするファイル (約 3 MB)、配布元、保存先を示して、進めてよいか聞く。
2. https://github.com/yuu-biz/hearthside-voice/releases から、`hearthside-<アプリのバージョン>-win-x64.zip` と `hearthside-<アプリのバージョン>-win-x64.zip.sha256` をダウンロードする。バージョンは [README.md](README.md) の「いまの状態」にある。ほかのサイトの zip は使わない。
3. SHA-256 を照合する。違ったら展開せず、利用者に伝える。

   ```powershell
   $zip = "hearthside-<アプリのバージョン>-win-x64.zip"
   (Get-FileHash $zip -Algorithm SHA256).Hash -eq (Get-Content "$zip.sha256").Split(" ")[0]   # True なら一致
   ```

4. 利用者が選んだ場所に展開する (`Expand-Archive $zip -DestinationPath <場所>`)。更新のときは、アプリを終了してから、同じ場所に上書きする (`-Force`)。0.4.18 までのアプリ (`companion.exe`) から替えるときは、別の場所に展開する。設定とトークンは、初回の起動で引き継ぐ。
5. `hearthside\hearthside.exe` の起動は利用者に頼む。「WebView2 ランタイム」がないと表示されたら、表示された Microsoft のページからのインストールを利用者に頼む。署名がないので、「Windows によって PC が保護されました」という警告が出ることを先に伝える。SHA-256 が一致していて、利用者がこのアプリを信頼するときだけ、利用者が「詳細情報」→「実行」を選ぶ。代わりに押さない。警告を出す機能やウイルス対策を無効にしない。
6. 接続に必要な 2 つを利用者に伝える。
   - トークン: `~/.config/hearthside/pc.token` の中身。画面や会話に出さず、ファイルの場所を伝えて、利用者にアプリへ入力してもらう。
   - 接続先の URL: サーバーがアプリと同じ PC (WSL2 など。動作は未確認) なら `http://127.0.0.1:8395`。別のマシンなら `https://` の URL が必要で、サーバーの前段に `tailscale serve` などを置く ([docs/serve.md](docs/serve.md))。この設定は、利用者に聞いてから行う。
7. 利用者に、Windows の「設定」→「プライバシーとセキュリティ」→「マイク」でデスクトップ アプリのマイクが許可されていることを確かめてもらい、「ねえ、ルナ」と話しかけてもらう。

詳しい使い方、更新、消し方は [clients/desktop-tauri/README.md](clients/desktop-tauri/README.md) にあります。

## 7. うまくいかないとき

`hearthside serve` のログを見ます。

| 症状 | 原因と対処 |
|---|---|
| `Python 3.14 以上が要ります` | `PYTHON=` で 3.14 以上を指定するか、Docker にする |
| `address already in use` | `[server] listen` を別のポートにする |
| `cannot read .../config.toml` | `--config` か `HEARTHSIDE_CONFIG` で場所を指定する |
| ログに `companion did not start` と `tts-settings.json` の `Permission denied` | 音声合成が未設定。`[voice]` を書く |
| ログに `speech to text` のエラー、`'' ... No such file` | 音声認識が未設定。`stt_exe` と `stt_model`、または `[ears]` を書く |
| 返事のところで `urlopen error` | LLM サーバーに届かない。`[llm] url` と、LLM サーバーが動いているかを見る |
| 返事のところで HTTP 404 や 400 | `[companion] model` の名前が違うか、`prime`・`first_alone` が `true` になっている |
| 最初の返事だけ遅い、または失敗する | LLM サーバーがモデルを読み込んでいる。失敗するなら `[llm] load_timeout_seconds` を延ばす |
| 音声が出るまでが遅い (Irodori-TTS) | 音声コーデックが CPU で動いている。GPU のメモリに余裕があれば `[companion] tts_codec_device = "cuda"` にする ([docs/models.md](docs/models.md)) |
| 頼んだ依頼が一覧に出ない | 返事の後に書き留めるので、出るまで数秒かかる。その前にサーバーを止めると残らない |
| 返事の文は出るが音声が 404 | トークンに `--private-voices` がない。`token remove` してから作り直す |
| アプリが「接続先」の URL を受け付けない | http は 127.0.0.1 だけ。別のマシンのサーバーには https の URL を使う |
| 401 / 403 | トークンが違う / 役割が足りない ([docs/serve.md](docs/serve.md)) |

## 8. 消す

```sh
scripts/uninstall.sh                  # プログラムだけ。会話などのデータ、モデル、設定は残る
scripts/uninstall.sh --purge-models   # モデルも消す
scripts/uninstall.sh --purge-all      # データ、モデル、設定も全部消す。「全部消す」の入力は利用者がする (代わりに入力しない)
```

先に `hearthside serve` を止めます。Docker のときは [docs/docker.md](docs/docker.md) の「消す」です。

## 報告すること

入れた場所、待ち受けのアドレス、本物の部品とダミーのままの部品、確かめたことと確かめていないこと、止め方と消し方を利用者に伝えます。トークンは中身ではなくファイルの場所を伝えます。

## 作り替える

| 変えたいもの | 差し替える場所 |
|---|---|
| LLM、音声認識、音声合成と、その置き場所 | 設定の `[llm]`、`[voice]`、`[ears]`、`[parts]`、`[use]` ([docs/house-config.md](docs/house-config.md))。ワーカーは標準入出力の JSON 行で動く別プログラム ([docs/plugins.md](docs/plugins.md)) |
| キャラクター、話し方、声 | `~/.config/hearthside/profiles/` ([docs/voice-recipe.md](docs/voice-recipe.md)) |
| 依頼を実行する AI エージェント | HTTP API か `hearthside-errands` ([docs/worker.md](docs/worker.md)、[examples/worker/](examples/worker/README.md)) |
| GPU の順番待ち、プロセスの起動方法、認証 | `hearthside.companion_ports` を実装し、設定の `[house]` に書く ([docs/serve.md](docs/serve.md)) |
| 画面やクライアント | API の仕様 [contract/hearthside-api-v1.json](contract/hearthside-api-v1.json) に合わせて作る |

使わない部品は、コードを消す前に設定で外します。外部エージェントは `[companion] worker = false`、管理画面は `[server] page = false`、音声合成は無音のダミーです。コードから外すときは、`grep -rn '<モジュール名>' server clients contract` で参照元を調べ、API を消すなら `contract/` とその試験も直します。

作り替えた後は、次を回します (Python 3.14 以上、Node 24 以上、ffmpeg)。

```sh
make setup && make test       # サーバー、アプリの中核部分、API の仕様、結合試験、公開前の検査
make test-install             # インストールと削除を変えたとき
```

差し替えた `companion_ports` の実装は、`hearthside.testing.contracts` の試験 (インターフェースの前提を満たすかを調べる) にもかけます。
