# 環境ごとの設定 (部品の配置、キャラクター、アプリ、外部エージェント)

接続先、キャラクター、外部エージェント、部品の配置は、利用者の環境ごとに違います。hearthside はこれらをコードに埋め込まず、設定として受け取ります。コードと設定では、この環境ごとの設定を `house` と呼びます (`house.json`、`[house]`、`House`)。

| 知りたいこと | 見る所 |
|---|---|
| LLM・音声認識・音声合成をどこで動かすか、起動中に切り替えるには | [部品の配置](#部品の配置-parts-と-use) (`hearthside serve` の `config.toml` に書く) |
| 依頼を引き受けた後に、依頼の文を書き直させる | [依頼の書き直し](#依頼の書き直し-rewrite) |
| キャラクターを作る・変える | [キャラクターの設定](#キャラクターの設定-exampleshouseprofiles) |
| Windows アプリをビルドするときの値 | [Windows アプリ](#windows-アプリ-exampleshousehousejson) |
| 外部エージェントをつなぐ | [外部エージェントの設定](#外部エージェントの設定) |
| 自分の Python サーバーに組み込む | [Python のサーバーに組み込む](#python-のサーバーに組み込む) |

`config.toml` のそのほかの項目は [serve.md](serve.md)、インストールは [install.md](install.md) と [docker.md](docker.md) にあります。例に使う [examples/house/](../examples/house/README.md) の名前とアドレスは、すべて架空のものです。

## 部品の配置 ([parts] と [use])

LLM、音声合成 (TTS)、音声認識 (STT) を、どの部品で動かすかを書きます。書かなければ、`[companion]`、`[voice]`、`[ears]` の設定から自動で作ります。1 台で動かすだけなら、書く必要はありません。配置ごとの見本は [examples/setups/](../examples/setups/README.md) にあります。

```toml
[parts.far-head]          # 部品の名前は自由に付ける
kind = "llm"
engine = "openai"         # OpenAI 互換の API (url) を呼ぶ。サーバーではモデルを読み込まない
url = "http://127.0.0.1:8181"
model = "chat-model"

[parts.cpu-voice]
kind = "tts"
engine = "worker"         # サーバーの子プロセス
command = ["/path/to/python", "/path/to/tts_worker.py"]
gpu = false               # GPU の排他制御を使わない

[parts.ears]
kind = "stt"
engine = "worker"         # exe・model・device・threads を書くと stt_* の設定より優先する

[use]                     # 役割ごとに使う部品。左から順に、使えるものを選ぶ
front = ["far-head"]      # 会話用の LLM
back = ["far-head"]       # 依頼の書き直し用の LLM。書かなければ front と同じ
tts = ["cpu-voice"]
stt = ["ears"]
```

- `kind` は `llm`、`tts`、`stt` のどれかです。使える `engine` は次のとおりです。
  - `llm`: `house` (`[llm] url` のサーバー。`Gate` を実装していれば、`model` を GPU に読み込ませる) と `openai` (`url` の OpenAI 互換 API)
  - `tts`、`stt`: `worker` (サーバーの子プロセス) と `http` (別のマシンの `hearthside-part`。`url` と `token_file` を書く)
- `at = "client"` は、アプリの PC で動く部品です。サーバーからは呼びません (下の「アプリの PC で動かす部品」)。どの役割にも、サーバーから呼べる部品が 1 つは必要です。
- GPU の排他制御を使うのは、サーバーに置いた `gpu = true` の部品だけです。`engine = "house"` の LLM は既定で `true`、ほかは既定で `false` です。LLM も音声合成も GPU を使わなければ、GPU の空きを待たずに会話を始めます。
- 部品に書いた値 (`model`、`url`、`command` など) は、対応する `[companion]` の設定より優先します。`[parts]` を書いたときは、依頼の書き直しの接続先も `back` で決まり、`rewrite_url` は使いません。
- 書き間違い (知らない `kind` やキー、存在しない名前、使える部品のない役割) があると、起動時に理由を出して止まります。

### 起動中に切り替える (プリセット)

```toml
[use.presets.game]        # プリセットの名前。書いた役割だけが切り替わる
tts = ["irodori-home"]
stt = ["haas-home"]
```

- `irodori-home` と `haas-home` は、上と同じように `[parts.irodori-home]`、`[parts.haas-home]` で定義しておく部品の名前です。
- 端末 (スコープ `companion`) とオーナーは、`GET /api/v1/parts` で部品の一覧を読み、`PUT /api/v1/parts/use` で切り替えられます。送るのは `{"preset": "game"}` か `{"use": {"tts": ["名前", ...]}}` です。Windows アプリでは「部品の組み合わせ」で選びます。
- 音声認識は次の発話から、LLM と音声合成は次の返事から切り替わります。返事の途中では変わりません。
- 新しい部品の準備ができてから切り替えます。準備に失敗すると、前の部品のまま 409 を返します。新旧の音声合成がどちらもサーバーの GPU を使うときだけ、先に前のものを止めます。新しいほうが起動しなければ、前のものに戻します。
- 先に前のものを止める切り替えは、GPU を待っている仕事があるときは断ります (409)。その仕事が先に GPU を使い、終わるまで返事ができなくなるためです。今の声のまま会話を続け、理由を画面に出します。待っている仕事があるかは、`Guard` の `someone_waits()` (`Guard` がなければ `Gate` の `waiting()`) で調べます ([plugins.md](plugins.md))。
- 別のマシンの部品につながらなくなると、その返事の処理が終わった後に、`[use]` に並べた次の部品へ切り替え、Windows アプリに通知します (API では `note`)。つながらなかった部品は、次に組み合わせを切り替えるまで使いません。

### 音声合成と音声認識を別のマシンに置く (hearthside-part)

別のマシンで `hearthside-part` を動かし、サーバーから HTTP で呼びます。

```sh
# 部品を置くマシンで (hearthside をインストールしておく)
hearthside-part token ~/.config/hearthside/part-tts.token            # トークンのファイルを作る (権限 600)
hearthside-part token ~/.config/hearthside/part-stt.token
hearthside-part tts --listen 127.0.0.1:8401 --token-file ~/.config/hearthside/part-tts.token \
  --command /path/to/tts/.venv/bin/python /path/to/hearthside/voice_worker/companion_tts.py
hearthside-part stt --listen 127.0.0.1:8402 --token-file ~/.config/hearthside/part-stt.token \
  --model-dir /path/to/models --command /path/to/speech worker /path/to/model --device cpu --threads 4
```

```toml
# サーバーの設定
[parts.far-voice]
kind = "tts"
engine = "http"
url = "https://other-pc.example.net:8401"            # 部品のマシンの、リバースプロキシの URL
token_file = "~/.config/hearthside/part-tts.token"   # 部品のマシンと同じトークン (サーバーにも権限 600 で置く)

[parts.far-ears]
kind = "stt"
engine = "http"
url = "https://other-pc.example.net:8402"
token_file = "~/.config/hearthside/part-stt.token"

[use]
tts = ["far-voice"]
stt = ["far-ears"]
```

- `--command` から後ろは、すべてワーカーのコマンドとして扱います。ほかのオプションは `--command` より前に書きます。
- 部品は、既定では 127.0.0.1 だけで待ち受けます。ほかのマシンから呼ぶときは、前段に `tailscale serve` などを置きます。
- すべての呼び出しにトークンが必要です。トークンは設定に書かず、ファイル (権限 600) で渡します。ログにも出しません。
- 説明文から作ったキャラクターの声と参照用の声は、部品のマシンの `--dir` に保存します。返事の音声は残しません。
- LLM がサーバーの GPU (`engine = "house"`) で、音声合成が別のマシンのときは、LLM のためだけに GPU を確保します。LLM も別の場所なら、サーバーは GPU を使いません。

### アプリの PC で動かす部品 (at = "client")

録音をサーバーへ送らず、アプリの PC で文字にする構成です。いま使えるのは音声認識だけです。

```toml
[parts.app-ears]          # アプリの PC で動く音声認識 (アプリが自分で呼ぶ)
kind = "stt"
engine = "http"
at = "client"
url = "http://127.0.0.1:8401"   # アプリの PC から見た URL

[use]
stt = ["app-ears", "ears"]      # この PC で動かしているアプリは app-ears、ほかの端末はサーバーの ears を使う
```

Windows アプリでは、`house.json` の `parts` にその PC の部品を書きます (書き方は [clients/desktop-tauri/README.md](../clients/desktop-tauri/README.md) の「house.json」)。PC の音声認識につながらないときは、その発話からサーバーの音声認識に切り替え、次に接続し直すまで続けます。

自分でクライアントを作るときの流れは次のとおりです。

1. 接続するたびに `POST /api/v1/device/parts` へ、自分で動かしている部品の名前を全部送ります (`{"parts": ["app-ears"]}`)。返事の `at_client` に、そのクライアントが受け持つ役割が入ります (`{"stt": "app-ears"}` など)。`[use]` の並びで、サーバーの部品より先に書いてあるときだけ入ります。
2. 音声認識を受け持つときは、録音の代わりに文字を送ります。呼びかけ待ちの間は `POST /api/v1/device/heard`、会話中は `POST /api/v1/conversation/heard` です (`seconds` は発話の長さ)。聞き間違いの修正、相づちや割り込みの判定は、サーバーが録音のときと同じように行います。
3. 1 の応答の `ears` には、音声認識に毎回渡す値 (言語、キャラクターの名前を含むプロンプト、語彙) が入ります。キャラクターを切り替えたら、1 をもう一度送って新しい値を受け取ります。

何も送らないクライアントは、サーバーの部品を使います。送った内容は、サーバーが再起動するまで有効です。

## 依頼の書き直し (`rewrite`)

依頼を短く引き受けた後に、直近の会話を読んで、依頼の文をそれだけで通じる形に書き直させることができます (仕組みは [architecture.md](architecture.md) の「依頼の前段と後段」)。`[companion]` に書きます。

| 設定 | 既定値 | 意味 |
|---|---|---|
| `rewrite` | `false` | 書き直しを使う。最初の返事は短く引き受けるだけになり、依頼の内容は 2 つ目の吹き出しで伝える |
| `rewrite_model` | `""` | 書き直しに使うモデル。空なら会話と同じモデル |
| `rewrite_url` | `""` | 書き直しに使う OpenAI 互換サーバーの URL。空なら会話と同じサーバー |
| `rewrite_thinking` | `false` | 思考 (reasoning) を使う (`chat_template_kwargs.enable_thinking`)。Gemma 4 26B-A4B を 12 GB の GPU で音声合成と一緒に動かした測定では、思考の有無で書き直しの正しさは変わらず、時間は思考なしが 3 秒、ありが 28 秒 (最大 121 秒) だった |
| `rewrite_max_tokens` | `4096` | 出力の上限 (思考も含む) |
| `rewrite_timeout_seconds` | `45` | この秒数を過ぎたら、簡単な書き直しに切り替える |
| `rewrite_preempt` | `true` | 新しい発言が来たら書き直しを止めて先に答え、後でやり直す。LLM サーバーが 2 つ以上を同時に処理できるとき (`--parallel 2` など) や、別のサーバーを使うときは `false` にする |

モデルを入れ替えながら使うプロキシで `rewrite_model` に別のモデルを指定すると、依頼のたびに入れ替えが起きます。別のモデルを使うときは、別のサーバー (`rewrite_url`) に置いてください。

## キャラクターの設定 (`examples/house/profiles/`)

[examples/house/profiles/](../examples/house/profiles/luna/character.yaml) に、既定のキャラクター `luna` (ルナ) と、もう 1 人の見本 `sora` (ソラ) があります。`[companion] profile` を書かなければルナになります。

```text
profiles/
  RULES.md               全キャラクター共通の話し方、知らないことの扱い、依頼の受け方
  HOUSE.md               この環境でできること
  luna/
    character.yaml       名前、呼び名、声、相づち、決まった返事、LLM のサンプリング設定
    SOUL.md              人柄と口調、話し方の例
    MEMORY.md            このキャラクターの記憶 (いまは空のファイル)
```

- 声は `voice_caption` (声の説明文) から作ります。声のファイルは同梱していません。作り方は [voice-recipe.md](voice-recipe.md) にあります。
- `character.yaml` の `heard_call`、`heard_fix`、`heard_words` は、聞き間違いを直す辞書です。初めは空なので、音声認識が実際に書いた形を足してください。
- LLM への指示文 (`system`) は、`SOUL.md` と `RULES.md`、`HOUSE.md` から自動で組み立てます。`character.yaml` には書きません。

`RULES.md` と `HOUSE.md` には、次の置き換えを書けます。

| 書き方 | 入るもの |
|---|---|
| `{name}` | `character.yaml` の `name` |
| `{{key}}`、`{{key\|既定の文}}` | `SOUL.md` の `# 決まりの差し込み` にある `## key` の本文 (キャラクターごとに、共通の決まりへ差し込む文) |
| `{{errands}}` | 外部エージェントの設定 (下) から作った、依頼の引き受け方の指示 |
| `{{others}}` | 切り替えられるほかのキャラクターの紹介 (名前と、`character.yaml` の `about`)。ほかにいなければ何も入らない。1 行に単独で書く |

キャラクターを書くときの注意:

- 外部エージェントの有無や、できること、ほかのキャラクターのことは `SOUL.md` に書きません。環境によって変わるため、上の置き換えで入れます。
- `# 話し方の例` に、依頼を引き受ける例を書きません。外部エージェントがない環境でも「調べてくるね」と答えてしまうためです。例を見せたいときは `# 頼みごとの例` に書きます。この節は、外部エージェントがあるときだけ LLM に渡ります。
- 指示文の中では、外部エージェントを「裏の係」と呼んでいます。`errand_words` で別の呼び名に置き換えられます。

見本を読み込めるかは、次で確かめられます (`make setup` の後)。

```sh
.venv/bin/python -c '
from hearthside.companion import load_character
c = load_character("examples/house/profiles/luna", ".")
print(c["id"], c["name"], len(c["system"]))
'
```

コードから新しいキャラクターを作るときは、`hearthside.companion.character_files.make_character()` に名前と人柄の文を渡します。必要なファイルを作り、検証してからパスを返します。

### 速い声 (`[companion.light_voices.<名前>]`)

キャラクターごとに、CPU だけで動く小さい音声合成 (chibi-tts) の声を足せます。用意のしかたは [docs/models.md](models.md) の「速い声」です。書かなければ、何も変わりません。

| 項目 | 意味 |
|---|---|
| `label` | 声の一覧に出す名前 |
| `character` | キャラクターの `id`。このキャラクターのときだけ一覧に出る |
| `python` | chibi-tts を入れた環境の Python。代わりに `command` (文字列の配列) で、起動のしかたや自作のワーカーを指定できる。`{TTS_CHIBI}` は同梱のワーカーのファイルに置き換わる |
| `model`、`yomi` | chibi-tts と chibi-yomi のモデルのフォルダー |
| `voice` | モデルに入っている声の名前。声が 1 つだけなら省ける |
| `threads` | 使う CPU のスレッド数 (既定は 2) |
| `words` | 語の読み。下の例のように書く |

```toml
[companion.light_voices.luna-fast.words]
"神戸さん" = "カンベサン"          # カタカナで書く
"担当の方" = "タントーノカタ'"     # ' は、音が下がる直前の拍の後ろに付ける (なければ自動で決まる)
```

- 声は、管理画面の「設定」か `PUT /api/v1/voice` で選びます。既定の声は変わりません。選んだ声は、再起動しても残ります。
- 選ぶと、そのワーカーを起動して (3 秒ほど)、次の返事から使います。いつもの声も読み込んだままなので、すぐに戻せます。ワーカーは、会話を終えて GPU を空けるときに一緒に止まります。
- ワーカーはサーバーの子プロセスで、メモリを 0.7 GB ほど使います。サーバーを systemd のサービスで動かし、メモリの上限 (`MemoryMax`) を付けているときは、別の枠で起動してください: `command = ["/usr/bin/systemd-run", "--user", "--scope", "-q", "-p", "MemoryMax=2G", "--", "<python の絶対パス>", "{TTS_CHIBI}"]`
- 話し方の指示 (`style_caption`) と感情のタグは効きません。`[warm]` や `<emphasis>` のようなタグの文字は、読み上げずに外します。話す速さ (`speed`) と音の調整 (`eq`) は効きます。
- 人を指す「方」は、前後の言葉ではっきりするときだけ「かた」と読ませます (「担当の方が来ます」)。「この方がいい」「駅の方へ」は「ほう」のままです。どちらとも取れる文は変えないので、間違えるときは `words` に足します。
- 速い声が文を作れなかったときは、その文をいつもの声で読みます。
- モデルや Python のファイルがなければ、一覧に出ません。それを選んでいたときは、いつもの声に戻ります。

## 外部エージェントの設定

`[companion]` に、外部エージェントの有無と、できることを書きます。LLM への指示がこれに合わせて変わります。

| キー | 既定値 | 意味 |
|---|---|---|
| `worker` | `true` | 外部エージェントがあるか。`false` なら依頼を記録しない。調べものや、送信・購入などを頼まれると、できないと答える。知っている範囲で答えられることと、短い文章のまとめや下書きは、返事の中で行う |
| `worker_can` | `["lookup", "write", "make", "act"]` | できること。`lookup` は調べもの、`write` は文章のまとめや下書き、`make` は画像や音声などのファイル作成、`act` は送信・購入・予約など (引き受ける前に 1 回確認する)。ここにない依頼は断る |
| `worker_results` | `画面の「アクティビティ」` | 結果をどこで見られるかの言い方。「どこに残るの？」と聞かれたときの答えに使う |

何も書かないと、外部エージェントがあり、すべての種類の依頼を渡せるものとして動きます。つながないうちは `worker = false` と書いてください。

外部エージェントの作り方と API は [worker.md](worker.md) にあります。ここでは、コマンドと監視プロセスに渡す設定を説明します。

`hearthside-errands` と `hearthside-errands-watch` は、環境変数 `ERRANDS_HOUSE` で指定した JSON ([examples/house/worker-house.json](../examples/house/worker-house.json)) から、トークンや監視するファイルの場所を読みます。サーバーの URL は環境変数 `ERRANDS_URL` でも渡せます。

```json
{
  "token": "~/.config/hearthside/worker.token",
  "state": "~/.local/state/hearthside/woken.json",
  "waker": "waker_example.py",
  "files": "~/.local/share/hearthside/companion/shared/errands.json"
}
```

監視プロセスは、`files` の更新と定期的な API の確認で、引き受け待ちの依頼を見つけ、`waker` の `wake()` を呼びます。見本の [waker_example.py](../examples/house/waker_example.py) は何もしないので、エージェントを起動するコマンドや Webhook の呼び出しに書き換えてください。読み込めるかは次で確かめられます。

```sh
ERRANDS_HOUSE=examples/house/worker-house.json .venv/bin/python -c '
from hearthside.worker import cli, watch
cfg = cli.house()
mod = watch.waker(cfg["waker"])
print("waker:", cfg["waker"], "wake():", mod.wake())
'
```

成果物のファイルは、`done` か `handed` に `--file` を付けて送ります (1 件に 10 個、1 つ 20 MB まで)。

```sh
hearthside-errands done <引き受けID> --summary "ロゴの絵ができたよ。" --file logo.png --file メモ.md
```

- 送れるのは、画像 (png・jpg・gif・webp)、pdf、テキスト (txt・md・csv) です。拡張子と中身の形式が合うものだけを受け取ります。
- ファイルは依頼のリストの隣 (`errand-files/<ID>/`、権限 600) に保存し、依頼が一覧から消えると一緒に消します。
- 依頼の一覧の `files` に、名前、種類、サイズ、`url` が入ります。スコープ `companion` か `tasks` で読めます。

## Windows アプリ (`examples/house/house.json`)

Windows アプリの既定値は `clients/desktop/src/main/defaults.mjs` に 1 か所で定義されています。環境ごとの値は [examples/house/house.json](../examples/house/house.json) のような JSON に書き、`house.json` という名前で `hearthside.exe` と同じフォルダーに置きます。ビルドのときに `--house` で渡して、zip に入れることもできます。

```json
{
  "connect": {
    "url": "https://companion.example.net",
    "https": [".example.net"],
    "http": ["127.0.0.1"],
    "hint": "つなぐ先は example.net の https の URL、または 127.0.0.1 にしてください。"
  },
  "pages": {
    "talk": "/companion",
    "record": "/companion/record"
  },
  "build": {
    "cache": "~/.cache/hearthside",
    "speech": "~/.cache/hearthside/speech",
    "silero": "~/.cache/hearthside/silero"
  },
  "app": {
    "before": []
  }
}
```

- `connect.url`: 初回設定画面に最初から入れておくサーバーの URL。
- `connect.https`: https で接続を許すホスト。`".example.net"` のようにドット始まりでドメイン指定、`"*"` で任意ホスト。
- `connect.http`: http で接続を許すホストの完全一致リスト (`"*"` やドメイン指定は不可)。
- `connect.hint`: 許可外の URL を入れたときに画面へ出す案内文。
- `connect.moved_from`: サーバーの URL を変えたときに、以前の URL を並べる。アプリに保存された URL がこのどれかなら、起動時に 1 回だけ `connect.url` に替える (利用者が選んだほかの URL は替えない)。`connect.url` も書く。
- `pages`: 大きいウィンドウなどからブラウザーで開くページのパス (`talk`、`record`)。省略するとボタンを出さない。
- `build`: Electron 版のビルド (`clients/desktop/scripts/build.mjs`) だけが参照する、Electron・speech.cpp WASM・Silero VAD の保存先。`speech` と `silero` を書かなければ、`--fetch` で取得した公式の配布物を使う。ビルドのときにアプリの配布物 (`house.json`) からは自動で除かれる。
- `app.before`: 以前のバージョンで別のアプリ ID やデータフォルダーを使っていた場合、初回起動時に 1 回だけ設定とトークンを引き継ぐための `[{"id": "...", "dataDir": "..."}]` リスト。

この JSON が正しい形かどうかは、`clients/desktop/src/main/house.mjs` の `readHouse()` と `settle()` で確認できます。

```sh
node -e 'import("./clients/desktop/src/main/house.mjs").then(m => console.log(m.settle(m.readHouse("examples/house/house.json"))))'
```

Windows アプリのビルドの手順は [clients/desktop-tauri/README.md](../clients/desktop-tauri/README.md) を参照してください。

## Python のサーバーに組み込む

自分の FastAPI アプリに hearthside を組み込むときは、必要なインターフェースだけを実装して `hearthside.companion_ports.House` に渡します。省略したものには、同梱の最小実装 (`NothingGate`、`NoVoices`、`Children`) を使います。型は [plugins.md](plugins.md) にあります。

```python
from hearthside import companion_ports as ports
from hearthside.companion import Companion
from hearthside.desk import Desk

house = ports.House(
    places=MyPlaces(...),       # 必須: 保存先、設定、LLM・声の接続先
    gate=MyGpuGate(...),        # 任意: GPU 排他・待ち行列・重い CPU 処理の抑制 (省略時は NothingGate)
    voices=MyVoices(...),       # 任意: 参照音声・latent 形式の音声の一覧 (省略時は NoVoices)
    launcher=MyLauncher(...),   # 任意: worker の起動・停止方法 (省略時は Children)
    status=MyHostStatus(...),   # 任意: マシンの状態を音声で答える (省略時は None)
    auth=MyAuth(...),           # API を登録するときに必須: 認証、スコープ (need)、オーナーの判定。.scopes に "answers" があるクライアントは、依頼の確認に答えられる
)

comp = Companion(house, log=print)
desk = Desk(house, comp, log=print)

# 自分の FastAPI アプリに API v1 を登録する (Windows アプリ向けと、会話・依頼・キャラクター・声)
from hearthside import api, desk as desk_routes
desk_routes.routes(app, house.auth, lambda: desk, save_recording, ApiError)
api.routes(app, house.auth, lambda: desk, save_recording, ApiError)
```

`save_recording(request, folder)` は、リクエストのボディを権限 600 のファイルに書いて、そのパスを返す関数です。`ApiError(status, code, message)` は、自分のアプリのエラーの型です (見本は `server/tests/fake_server.py`)。

`Places` は、次の 3 つの場所を返します。

- `root`: 相対パスの基準フォルダー
- `profiles`: `RULES.md`、`HOUSE.md`、キャラクターのフォルダーがある場所
- `data()`: 会話や依頼を保存するフォルダー。バージョン管理には入れず、バックアップの対象にする

LLM の接続先は `Places.llm()` で返し、モデル名は `Places.settings("companion")` の `"model"` に書きます。

```python
def llm(self):
    return {"url": "http://127.0.0.1:8080", "load_timeout_seconds": 30}
```

よく変える設定は次のとおりです。

- `[companion]` と `[desk]` の上書き (この文書の `[companion]` は `Places.settings("companion")` が返す辞書、`[desk]` は `Places.settings("desk")` のこと): 既定値はすべて `hearthside.companion.defaults` の `DEFAULTS` と `DESK` にあり、`Places.settings("companion")` / `Places.settings("desk")` で変えたいキーだけを上書きします。
- 音声合成:
  - 既定 (Irodori-TTS v5): `Places.voice()` にリポジトリ・チェックポイント・環境変数を渡し、`Places.voice_worker()` で `[<irodori の python>, hearthside.voice_worker.TTS]` を返す。
  - speech.cpp 上の Irodori v5 MF: `[companion] tts_worker` に `[<python>, hearthside.voice_worker.TTS_MF, <speech 実行ファイル>, <モデル .gguf>]` を入れ、`tts_needs_ref` も `True` にする。いずれの `hearthside.voice_worker.*` も、ワーカーのファイルのパス (文字列)。
  - 自作の TTS: [docs/plugins.md](plugins.md) の音声合成ワーカーのプロトコルに対応したコマンドを `[companion] tts_worker` に渡す。
- 音声認識: `[companion]` の `stt_exe`、`stt_model`、`stt_model_dir`、`stt_device`、`stt_threads`、`stt_hint_as`、`vad_exe`、`vad_wasm_dir` を設定します。
- 実装の確認: `Places`、`Gate`、`Voices`、`Launcher` を実装したら、`hearthside.testing.contracts` の `PlacesContract`、`GateContract`、`VoicesContract`、`LauncherContract` を `unittest.TestCase` に継承させて実行します。
