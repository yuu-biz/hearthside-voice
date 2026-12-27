# hearthside

OpenAI 互換の LLM に日本語の音声入力と音声出力を付け、時間のかかる依頼は外部の AI エージェントに渡す、自分のマシンで動かす音声フロントエンドです。LLM サーバーと、音声認識・音声合成のモデルは自分で用意します。

サーバー (Python、Linux と macOS 向け) と、マイクとスピーカーを受け持つ Windows アプリでできています。アプリに「ねえ、ルナ」のようなウェイクワードで呼びかけて話すと、サーバーがその音声を文字にして LLM に渡し、返事を音声にしてアプリに返します。

- **すぐ返す会話**: LLM の返事を文ごとに音声にして、できた文から再生します。話しかけると読み上げを止めます。
- **定型応答**: 時刻、タイマー、日本の天気は、LLM を使わずに返します。
- **依頼の受け渡し**: 調べものや作業は「依頼」として記録し、外部の AI エージェントやスクリプトに渡して、結果を音声と画面で伝えます。エージェント本体は含みません。
- **部品の差し替えと配置**: LLM、音声認識 (STT)、音声合成 (TTS) は、それぞれ別の実装に替えられます。サーバーと同じマシンでも、別のマシンでも動かせます。音声認識は、Windows アプリを使う PC でも動かせます。

English: [README.en.md](README.en.md)

## いまの状態

- バージョン: 0.4.37 (サーバー)、0.4.19 (Windows アプリ)
- LLM: API キーなしで呼べるサーバーにだけつながります。OpenAI のような、キーが必要なサービスには未対応です。
- 言語: 日本語だけに対応しています。ウェイクワード、割り込みと相づちの聞き分け、定型応答、依頼の判定が日本語を前提にしています。
- 音声で会話するには Windows アプリが要ります。サーバーがブラウザーに出すのは、依頼・記録・設定の管理画面だけです。
- Windows アプリ (x64) は、[GitHub のリリース](https://github.com/yuu-biz/hearthside-voice/releases) に zip があります。インストーラーと署名はありません。
- サーバーは 127.0.0.1 だけで待ち受けます。Tailscale は必須ではありません。アプリとサーバーが同じ PC なら追加の設定は不要で、別のマシンから接続するときは HTTPS のリバースプロキシを使います (下の「サーバーへの接続」)。
- 自動試験は、サーバーは Linux、アプリは Linux と Windows で回しています。macOS は、インストールスクリプトが対象にしていますが、動作は未確認です。

## 必要なもの

| 用途 | 必要なもの |
|---|---|
| ダミー部品で試す | Docker。または Python 3.14 以上と ffmpeg。GPU とモデルは不要 |
| 音声認識を使う | speech.cpp と音声認識モデル (約 340〜630 MB)。CPU で動く |
| 会話する | OpenAI 互換の LLM サーバー (llama-server、Ollama、LM Studio、vLLM など) |
| 音声で返事を聞く | Irodori-TTS とその Python 環境、モデル (4.8 GB)、GPU。または自分の音声合成プログラム |

モデルは同梱していません ([NOTICE](NOTICE))。取得のしかたは [docs/models.md](docs/models.md) にあります。

## はじめかた

### AI エージェントに入れてもらう

Claude Code や Codex などのコーディングエージェントに、このリポジトリを開かせて、次のように頼みます。

> このリポジトリの AGENTS.md を読んで、hearthside をこのマシンに入れて、動くところまで確かめて。

[AGENTS.md](AGENTS.md) に、環境の調べ方、入れ方の選び方、先に利用者へ確認すること、動作確認のしかたを書いてあります。

### Docker で試す (GPU もモデルも不要)

ダミーの LLM・音声認識・音声合成でサーバーを起動します。ポートは 127.0.0.1 にだけ公開します。

```sh
docker compose -f docker/compose.yaml --profile fake up -d --build
docker compose -f docker/compose.yaml --profile fake exec fake hearthside token add pc --private-voices --config /opt/hearthside/fake.toml
curl -s -H "Authorization: Bearer <表示されたトークン>" http://127.0.0.1:8395/api/v1/device
docker compose -f docker/compose.yaml --profile fake down
```

### 手で入れる

自分のホームディレクトリの中にインストールします (sudo は不要。Python 3.14 以上と ffmpeg が必要)。

```sh
scripts/install.sh                                   # ~/.local/share/hearthside と ~/.config/hearthside
export PATH="$HOME/.local/share/hearthside/bin:$PATH"
hearthside models fetch speechcpp-cpu-linux stt-haas  # 音声認識 (Linux x64 用。取得の前に URL・サイズ・ライセンスを表示して確認)
${EDITOR:-nano} ~/.config/hearthside/config.toml      # 下の 3 つを書く
hearthside check                                     # 設定を読めるか
hearthside token add pc --private-voices             # Windows アプリ用のトークン (表示は 1 回だけ)
hearthside token add me --role owner                 # 管理画面用のトークン (同上)
hearthside serve                                     # 127.0.0.1:8395
```

`--private-voices` は、返事の音声を受け取る権限です。ないと、文だけが届きます。管理画面は、ブラウザーで `http://127.0.0.1:8395/` を開き、管理画面用のトークンで入ります。

`config.toml` に書くのは次の 3 つです。

1. **LLM**: `[llm] url` に自分の OpenAI 互換サーバーの URL (`/v1` の手前まで)、`[companion] model` にモデル名を書きます。`companion` は、コードと設定で使っている会話エンジンの名前です。
2. **音声認識**: `models fetch` が最後に表示した値を `[companion]` に書き写します。
3. **音声合成**: `[voice] worker` に音声合成のプログラムを書きます。まず無音で試すなら、作られた `config.toml` にある「試しに無音で」の行を参考に `worker` を書きます。Irodori-TTS を使うときは `worker` を書かず、別の 3 つの項目を書きます。準備のしかたは [docs/models.md](docs/models.md) にあります。

依頼を実行する外部エージェントをつながないなら、`[companion]` に `worker = false` も書きます。書かないと、実行する相手がいないのに、会話で依頼を引き受けてしまいます。

消すときは `scripts/uninstall.sh` です。会話などのデータ、モデル、設定は残ります (`--purge-all` で全部消します)。

### Windows アプリを入れる

サーバーが動いてから、Windows の PC (x64) で行います。

1. [リリース](https://github.com/yuu-biz/hearthside-voice/releases) から `hearthside-<バージョン>-win-x64.zip` と、同じ名前に `.sha256` が付いたファイルをダウンロードします。
2. PowerShell で zip の SHA-256 を調べ、`.sha256` の中の値と同じことを確かめます。違うときは使わず、ダウンロードし直します。

   ```powershell
   Get-FileHash .\hearthside-<バージョン>-win-x64.zip -Algorithm SHA256
   Get-Content .\hearthside-<バージョン>-win-x64.zip.sha256
   ```

3. zip を好きな場所に展開し、`hearthside` フォルダーの `hearthside.exe` を起動します。画面の表示には、Windows に入っている WebView2 を使います (ないときは入手先を表示します)。アプリに署名がないので、Windows が「Windows によって PC が保護されました」と警告します。2 の値が一致していて、このアプリを信頼するときだけ、「詳細情報」→「実行」で起動します。
4. `hearthside token add pc --private-voices` で作ったトークンと、「接続先」にサーバーの URL を入れて、「つなぐ」を押します。

接続先の URL は、次の「サーバーへの接続」の表のとおりです。

マイクの設定、更新、0.4.18 までのアプリからの替え方、消し方、うまくいかないときは [clients/desktop-tauri/README.md](clients/desktop-tauri/README.md) にあります。

### サーバーへの接続

Tailscale は必須ではありません。

| サーバーの場所 | 必要なもの | 接続先の URL |
|---|---|---|
| アプリと同じ PC (WSL2 など。動作は未確認) | トークンだけ | `http://127.0.0.1:8395` |
| 別のマシン | トークンと、サーバーの前段に置く HTTPS のリバースプロキシ (Caddy、nginx、`tailscale serve` など) | `https://` で始まる URL |

`tailscale serve` を使う場合は、管理画面にトークンなしで、Tailscale のログイン名で入ることもできます。これは任意の機能です。Caddy の設定例とログイン名の登録のしかたは [docs/serve.md](docs/serve.md) にあります。

### 部品を動かす場所を選ぶ

設定の見本が [examples/setups/](examples/setups/README.md) に 4 つあります。1 台の GPU サーバーで全部動かす、音声の部品だけ別のマシンに置く、音声認識をアプリの PC で動かす、GPU のない 1 台で動かす、の 4 つです。

詳しい手順は [docs/install.md](docs/install.md)、[docs/docker.md](docs/docker.md)、[docs/serve.md](docs/serve.md) にあります。

## LLM のつなぎ方

`POST /v1/chat/completions` (ストリーミングあり) を持つサーバーにつなげます。`config.toml` に書きます。

```toml
[llm]
url = "http://127.0.0.1:11434"   # /v1 の手前まで。例は Ollama

[companion]
model = "<サーバーでのモデル名>"
prime = false                    # プロンプトの先読み (llama-server 用) を使わない
first_alone = false              # 最初の文だけを先に作らせる動作を使わない
```

`prime` と `first_alone` は、最初の返事を速くするための設定です。`prime` は、llama-server の独自 API でプロンプトを先に処理させておきます。`first_alone` は、最初の短い文だけを先に作らせて読み上げを始め、続きを別のリクエストで書かせます。assistant メッセージの続きを生成できるサーバーで使えます。対応が分からないときは、どちらも `false` にします。

## やらないこと

1. **エージェントを内蔵しない。** ツールの実行、ブラウザーの操作、コードの実行は外部エージェントの仕事です。hearthside は依頼の記録と受け渡しだけをします。
2. **モデルを配布しない。** LLM・音声合成・音声認識のモデルは同梱せず、つなぎ方と取得元だけを示します。
3. **GPU のスケジューラーを持たない。** GPU の排他制御をつなぐインターフェースはありますが、実装は利用者の環境に合わせて用意します。なくても動きます。
4. **取り消せない操作に、声の「はい」を使わない。** 外部エージェントが送信、購入、予約、削除、設定変更の確認を求めたときは、管理画面か Windows アプリの画面で答えます。音声の返事では進みません。
5. **文字入力を主役にしない。** 音声が使えないときの補助として扱います。
6. **複数人での同時利用に対応しない。** 1 つのサーバーに利用者は 1 人、会話は 1 本です。声による本人確認もしません。
7. **インターネットに直接公開しない。** LAN や VPN など、プライベートネットワークの中で使う前提です。
8. **画像や動画を自分では作らない。** 頼まれたら、外部エージェントへの依頼にします。

## リポジトリの構成

| 場所 | 中身 |
|---|---|
| `AGENTS.md` | このリポジトリを入れる・作り替える AI エージェント向けの手順 |
| `server/` | Python パッケージ `hearthside` (サーバー、コマンド) とその試験 |
| `clients/desktop-tauri/` | Windows の常駐アプリ (Tauri)。[説明](clients/desktop-tauri/README.md) |
| `clients/desktop/` | Windows アプリの画面、音声、判断の JavaScript と、0.4.18 までの Electron 版。[説明](clients/desktop/README.md) |
| `contract/` | サーバーとクライアントの間の API v1 の仕様。[説明](contract/README.md) |
| `docker/` | Docker のイメージと Compose の設定 |
| `examples/serve/`、`examples/setups/` | サーバーの設定の見本と、部品の配置ごとの見本 |
| `examples/house/` | キャラクター (ルナ、ソラ) と、環境ごとの設定の見本。[説明](examples/house/README.md) |
| `examples/worker/` | 依頼を受け取って結果を返す外部エージェントの最小の見本 |
| `docs/` | 文書 (下の一覧) |
| `scripts/` | インストールと削除、ダミー部品での起動、リポジトリを公開する前の検査、天気の場所の聞き取りに使う地名の表の生成 |

コードと設定には、`companion` (会話エンジン)、`house` (利用者の環境)、`errand` (依頼)、`worker` (外部エージェント) などの名前が出てきます。意味は [docs/glossary.md](docs/glossary.md) にまとめました。

## 開発する

Python 3.14 以上、Node 24 以上、ffmpeg が必要です。GPU とモデルは不要です。

```sh
make setup           # .venv と依存パッケージを、このフォルダーの中に入れる
make fake-server     # ダミーの LLM・音声認識・音声合成でサーバーを起動 (127.0.0.1 の空きポート)。Ctrl-C で終了
make test            # 試験一式
```

`make fake-server` は、接続先とダミーのトークンを 1 行の JSON で出力します。別の端末から呼び出せます。

```sh
curl -s -H 'Authorization: Bearer good' http://127.0.0.1:<port>/api/v1/device
```

### 自分の Python プログラムに組み込む

`hearthside serve` を使わずに、自分の FastAPI アプリへ組み込むこともできます。

```sh
pip install "hearthside @ git+https://github.com/yuu-biz/hearthside-voice@v0.4.37"
```

そのバージョンのタグがないときは、`@` の後ろにコミットかブランチの名前を書きます。取得済みのフォルダーからなら `pip install .` でも入ります。

| モジュール・コマンド | 中身 |
|---|---|
| `hearthside.companion` | 会話エンジン (`Companion`。LLM・音声合成・音声認識の呼び出し、聞き取りの判定、履歴、キャラクター) |
| `hearthside.api` | 会話・依頼・キャラクター・声の API (`routes`) |
| `hearthside.desk` | Windows アプリ向けの API (`Desk`、`routes`) |
| `hearthside.serve`、`config_file`、`tokens`、`web` | 単体で動くサーバー (`hearthside serve`)、設定ファイル、トークン、エラー形式と録音の一時保存 |
| `hearthside.companion_ports` | 利用者の環境に合わせて差し替えるインターフェース。`House` が、保存先と設定 (`Places`)、GPU の排他制御 (`Gate`)、声の一覧 (`Voices`)、プロセスの起動 (`Launcher`)、サーバーの状態 (`Status`)、認証 (`Auth`) をまとめる |
| `hearthside.errands`、`hearthside.quick` | 依頼の記録、定型応答 |
| `hearthside.voice_worker` | 音声合成のワーカープロセス |
| `hearthside.worker` | 外部エージェント用のコマンド (`hearthside-errands`) と、依頼の監視 (`hearthside-errands-watch`) |
| `hearthside.testing` | 差し替えた部品がインターフェースの前提を満たすかを調べる試験 (`contracts`) と、ダミー部品 |

組み込み方は [docs/house-config.md](docs/house-config.md)、インターフェースの型は [docs/plugins.md](docs/plugins.md) にあります。

## 文書

- 入れる・動かす: [install.md](docs/install.md)、[docker.md](docs/docker.md)、[models.md](docs/models.md)、[serve.md](docs/serve.md)
- 設定する: [house-config.md](docs/house-config.md) (環境ごとの設定、部品の配置と切り替え)、[voice-recipe.md](docs/voice-recipe.md) (キャラクターの声の作り方)
- つなぐ・差し替える: [worker.md](docs/worker.md) (外部エージェント)、[plugins.md](docs/plugins.md) (インターフェースとワーカーのプロトコル)、[contract/README.md](contract/README.md) (API の仕様)
- 内部を知る: [architecture.md](docs/architecture.md)、[testing.md](docs/testing.md)、[glossary.md](docs/glossary.md) (用語)
- 参加する: [CONTRIBUTING.md](CONTRIBUTING.md)、[SECURITY.md](SECURITY.md)

## ライセンス

[MIT](LICENSE)。使っている OSS、同梱物、別に取得するモデルとデータのライセンスは [NOTICE](NOTICE) にあります。
