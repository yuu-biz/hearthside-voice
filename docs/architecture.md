# 内部の構成

hearthside は、会話エンジンと依頼の記録を 1 つのサーバー (`server/hearthside/`) に置いています。LLM、音声合成 (TTS)、音声認識 (STT)、GPU の排他制御などの周辺部品は、インターフェースを介して差し替えられます。Windows アプリ (`clients/desktop-tauri/`) とは、仕様を決めた HTTP と SSE の API (`/api/v1/`) でつなぎます。コードに出てくる名前は [glossary.md](glossary.md) にまとめています。

## 全体の流れ

会話には設定した LLM ですぐに答えます。時間のかかる仕事は依頼のリスト (`errands.json`) に記録し、外部エージェントへ渡します。

```text
Windows アプリなどのクライアント
  │ 録音(音声)
  ▼
音声認識 (companion/ears.py: Stt, speech.cpp worker)
  │ 文字起こし
  ▼
判定 (call.py: Call, companion/judge.py)
  ├─ 呼びかけでない / 雑音 / エコー -> 無視または聞き返し
  ├─ 規則で即答できる -> 定型応答 (quick.py: 時刻・タイマー・天気, Status)
  └─ 会話へ
        ▼
      会話エンジン (companion/session.py: Companion, flow.py, history.py)
        ├─ LLM (companion/llm.py: ServerModel -> OpenAI 互換 /v1/chat/completions)
        ├─ 文の区切り (companion/sentences.py: Sentences, Reader)
        │    └─ 音声合成 (companion/voice.py: Voice -> voice_worker/companion_tts.py) -> WAV を順次返す
        └─ 時間のかかる仕事を頼まれた -> 依頼のリスト (errands.py: Errands, shared/errands.json)
                                   │
                                   ▼
                                 外部エージェント (worker/watch.py -> waker -> worker/cli.py)
                                   │ 結果を API で書き戻し
                                   ▼
                                 次の会話の切れ目に、音声と画面で伝える
```

会話と外部エージェントを分けているため、外部エージェントが止まっていても会話・時刻・タイマーは動き続けます。また、外部エージェントに渡るのは、記録した依頼の文と、直前の話題の要点だけです。録音と会話全体は渡しません。

## サーバーの部品とモジュール

Python パッケージ `hearthside` の主なモジュールと役割は次のとおりです。

### 会話エンジン

| モジュール | 主なクラス・関数 | 役割 |
|---|---|---|
| `hearthside.companion.session` | `Companion` | 会話セッション全体。起動・停止、GPU 保持、先読み (`prime` / `ahead`)、無通信時の自動停止、状態表示 (`view`) |
| `hearthside.companion.flow` | `FlowMixin` | 1 往復の実行 (`turn`)、固定の返事 (`hold_reply`)、外部テキストの読み上げ (`speak`)、依頼の検出 (`errand_offered`) と結果の読み上げ (`tell_news`)、記録の読み出し (`record`) |
| `hearthside.companion.history` | `History`、`now_text`、`estimate_tokens` | キャラクターごとの会話状態 (`state.json`) と追記ログ (`log.jsonl`)、プロンプトの組み立て、トークン上限を超えたときの要約 (`summary_request`) |
| `hearthside.companion.sentences` | `Sentences`、`Reader`、`one_file` | LLM のストリーミング出力を文や読点で区切り、音声合成ワーカーへ順次渡して WAV クリップを作る |
| `hearthside.companion.reactions` | `ReactionsMixin`、`reaction_kind` | 返事を作っている間の短い相づち (「うん。」など) の判定と事前生成 |
| `hearthside.companion.characters` | `CharacterMixin`、`load_character`、`profile_path`、`profile_stems`、`active_profile` | プロファイルの読み込み、キャラクター一覧、会話途中でのキャラクター切り替え (`next_profile`)、旧 ID からの移行 (`move_former`) |
| `hearthside.companion.character_files` | `read_folder`、`assemble`、`make_character`、`check_character` | フォルダー形式のプロファイル (`RULES.md`、`HOUSE.md`、`character.yaml`、`SOUL.md`、`MEMORY.md`) の組み立てと検証、新規キャラクターの自動生成 |
| `hearthside.companion.defaults` | `DEFAULTS`、`DESK`、`CHARACTER`、`NEW_CHARACTER`、`read` | `[companion]` と `[desk]` とキャラクターの既定値を 1 か所に集約 |
| `hearthside.companion.config` | `CompanionError`、`Stopped`、`settings`、`ID_RE`、`AUDIO_RE` | 定数、例外、環境ごとの設定に既定値を重ねる読み出し |

### LLM

- モジュール: `hearthside.companion.llm`
- インターフェース: `LanguageModel` Protocol (`stream`、`classify`、`upstream`、`complete`)
- 同梱実装: `ServerModel`
  - `house.places.llm()` から `url` と `load_timeout_seconds` を読み、`POST <url>/v1/chat/completions` を呼ぶ。
  - 返事の生成は `stream: true`、要約や短い割り込み判定は `stream: false` (`chat_once`)。
  - `prime: true` のときだけ `llama-server` 向けの先読み (`upstream`: `/upstream/<model>/apply-template` と `/completion`) を試みる。失敗しても会話は継続する。
  - 同じ語の繰り返しループを切る `unstick()` を持つ。

### 音声合成 (TTS)

- モジュール: `hearthside.companion.voice`、`hearthside.voice_worker`
- インターフェース: `SpeechSynthesis` Protocol (`speak`)
- 同梱実装: `Voice`、`VoiceChoiceMixin`
  - `Voice` は `house.gate.wrap()` と `house.launcher.command("voice", ...)` を通して音声合成ワーカープロセスを起動し、標準入出力の JSON 行で `load` / `speak` / `character` をやり取りする。
  - GPU を使う部品の一覧は `gpu_parts(tts_server=..., llm_server=...)` で作り、`Gate` に渡す。
  - 同梱のワーカー は `companion_tts.py` (Irodori-TTS v5。`hearthside.voice_worker.TTS` がそのファイルのパス) と `companion_tts_mf.py` (speech.cpp 上の Irodori v5 MF。`hearthside.voice_worker.TTS_MF`)。
  - 声の選択 (`VoiceChoiceMixin`) は、キャラクター自身の声 (`OWN = "@character"` または説明文から作る声) と、`house.voices` が返す参照音声のどちらかを扱う。

### 音声認識 (STT)

- モジュール: `hearthside.companion.ears`、`hearthside.voiced`
- インターフェース: `SpeechRecognition` Protocol (`alive`、`start`、`stop`、`transcribe`、`drop_early`)
- 同梱実装: `Stt`、`EarsMixin`
  - `decode_audio()` が外部コマンド `ffmpeg` で録音を 16 kHz モノラル 16-bit PCM へ変換する。
  - 録音の一時ファイルは `XDG_RUNTIME_DIR` (tmpfs) の下の `hearthside-listen-*` に置き、文字起こし後にすぐ消す。
  - `Stt` は `speech.cpp` の `speech worker` を `house.launcher.command("ears", ...)` で起動し、JSON 行プロトコルで文字起こしを行う。発話の途中での先行認識 (`early=True`) の途中で新しい要求が来たら `drop_early()` で `cancel` を送る。
  - `EarsMixin` は無音判定 (`loudest_db`)、有声区間判定 (`voiced_ms`)、サーバー側 VAD (`vad_exe`)、エコー除去、聞き間違い判定を通して会話に渡す。

### 判定

- 呼びかけ判定: `hearthside.call.Call`
  - キャラクターの `name`、`heard_as`、`heard_call`、`heard_fix`、`heard_words` を使い、呼びかけ待ちの間の発言が呼びかけかどうかを判定し、名前の書き違いを直す。
- 聞き取り・割り込み判定: `hearthside.companion.judge`
  - `intent_of()`: 読み上げ中の割り込みを `aizuchi` (相づち、読み上げ継続) / `stop` (制止) / `talk` (新しい話) に分ける。これは規則だけの判定。規則で決まらない短い文を LLM に聞くのは `EarsMixin` の側で、`intent_llm: true` のときだけ。
  - `hold_of()`: 「ちょっと待って」「静かにしてて」などを検出し、LLM を呼ばず固定文 (`HOLD_TEXT` / キャラクターの `holds`) で返す。
  - `ending_of()`: 文末が完結しているか途中か (`OPEN_END` / `DONE_WORDS`) を判定し、クライアントの待ち時間に使う。
  - `strip_echo()` / `echo_score()`: 直近の読み上げ (`echo_window_seconds`) をマイクが拾ったエコーを除く。
  - `judge_heard()`: 空・短すぎ・フィラー (`FILLERS`) ・音声認識のハルシネーション (無音などから作られた文。`HALLUCINATIONS`)・崩れた文字列をふるい分ける。

### 定型応答

- モジュール: `hearthside.quick`、`hearthside.weather`
- `Quick` は LLM も GPU も使わずに、規則で即答する。
  - 時刻・日付・曜日 (サーバーの時計)
  - タイマーの設定・残り時間・取り消し (状態は `shared/timers/` に保存。鳴らすのはクライアント側)
  - 天気 (`weather.py`、気象庁の予報 JSON を取得・キャッシュ。日本の地名向けで `stations.tsv` と `wards.tsv` を使う)
  - サーバーのマシンの状態 (`house.status` が渡されているときだけ、その `kind` / `answer` で答える)
- 呼びかけ待ちの間 (`/api/v1/device/summon`) でも、時刻とタイマーは GPU を使わずに返せる。

### 依頼の前段と後段 (設定 `rewrite`)

すぐ返す前段と、考えてから言い直す後段に分ける。最初の返事は前段だけで決め、後段を待たない。

1. **前段** (会話用の LLM、思考なし): 依頼なら短く引き受ける (「うん、調べてくるね。」)。内容を言い直す必要はない。発言が依頼だと分かるときは、引き受けた文で返事を打ち切る (`flow.taken_end`。続きの「何を調べてほしいか教えて？」は言わない)。依頼かどうかは、返事の言い方 (`errand_rules.TAKEN` など) と、利用者の発言 (`errand_rules.wanted`) で決める。前段が「何を？」と聞き返しても、発言が依頼なら後段に回す。
2. **後段** (`flow.FlowMixin._back_stage`、`_rewrite`): 直近の 6 往復を読み、頼みを「それだけで通じる」文に書き直す。対象を補い、聞き間違いを直し、言い直しは新しい方を採る。思考もさせられる (`rewrite_thinking`、既定は切)。モデルと接続先は設定で選ぶ (`rewrite_model`、`rewrite_url`)。
3. **2 つ目の吹き出し**: 書き直したら依頼のリストに記録し、内容を言い直す短い文を、通知 (`Errands.news()`、`state: "say"`) の 1 件にする。クライアントは次の会話の切れ目に `/errands/news/tell` を呼び、読み上げさせる。返事がもう同じことを言っていたら (`errand_rules.said_already`)、2 つ目は言わない。解釈に自信がないときだけは、すぐには記録しない。「〇〇のことだよね？」と 1 回確認し、「うん」なら、その解釈で作った文を記録する。
4. **LLM の同時処理数が 1 のとき**: 前段と後段が同じ枠 (スロット) を使う設定 (`rewrite_preempt`) では、新しい発言が来たら後段を止めて先に答え、その後で後段をやり直す。

後段が答えないとき (エラー、タイムアウト) は、後段なしの短い書き直し (`errand_rules.request`) に戻る。

### 依頼の記録

- モジュール: `hearthside.errands`、`hearthside.errand_rules`
- `errand_rules.py`: 会話の中から依頼の意図や確認への返事を見分ける規則を 1 か所に集めている。
- `Errands`: 依頼のリスト (`<data>/companion/shared/errands.json`) を読み書きする。
  - 状態: `written` (書き留めた) -> `running` (外部エージェントが引き受けた) -> `asking` (オーナーの確認待ち) / `handed` (別のエージェントやサービスに渡した) / `done` (完了) / `failed` (失敗) / `cancelled` (取りやめ)。
  - 引き受け時に引き受け ID (`claim`) を発行し、以後の状態更新に必須にして二重実行を防ぐ。30 分連絡がない `running` は一覧に戻す。
  - 送信・購入・予約・削除・設定変更など危ない操作は `asking` で止め、管理画面か、`--answers` 付きのトークンの端末からの答えだけで進める (声では進めない)。取り消せる軽い確認 (`ask_kind: light`) は、声でも答えられる。
  - キャラクター切り替えの規則: 仕事は全キャラクター共通の `shared/errands.json` に持ち、各件に頼んだキャラクター (`origin`) と知らせたキャラクター (`told_by`) を記録する。アクティビティ一覧は全キャラクター共通だが、チャット欄の吹き出しは頼んだキャラクターと知らせたキャラクターに分けて出し、別のキャラクターで完了を伝えるときは頼んだ相手の名を添える。

### 外部エージェント

- モジュール: `hearthside.worker.cli`、`hearthside.worker.watch`
- `hearthside-errands` (`cli.py`): 外部エージェントが依頼の API (`/api/v1/errands`。`/api/v1/companion/errands` は同じ API の前の名前) を操作する CLI (`list`、`show`、`take`、`beat`、`done`、`failed`、`handed`、`ask`、`waiting`)。
- `hearthside-errands-watch` (`watch.py`): `errands.json` の更新時刻と定期ポーリングを見て、待っている仕事があれば、設定した `waker` の `wake()` を呼ぶ常駐プロセス。

### 差し替え用インターフェース

- モジュール: `hearthside.companion_ports`
- サーバー本体が利用者の環境 (保存先・GPU 管理・声の一覧・プロセス起動・マシンの状態・認証) を直接 import せず、`House` にまとめた 6 つのインターフェース (`Places`、`Gate`、`Voices`、`Launcher`、`Status`、`Auth`) 経由で受け取る。
- 詳しい型と規則は [docs/plugins.md](plugins.md) にまとめている。

## データの保存先

データの保存先 (`Places.data()` が返す `<data>`) とプロファイルの保存先 (`Places.root` と `Places.profiles`) は次のように分かれる。フォルダーは権限 700、ファイルは 600 で作る。

### 実行時データ (`<data>/companion/`)

```text
<data>/companion/
  active.json              最後に選んだプロファイル名
  shared/                  全キャラクター共通 (companion_shared.py)
    errands.json           依頼のリスト
    quick.json             天気の場所など
    timers/                実行中のタイマーと読み上げ音声
    weather/               天気予報のキャッシュ
  <character_id>/          キャラクターごとの会話と音声
    state.json             要約、最近の往復、トークン数、ターン数
    log.jsonl              発言・返事・要約の追記ログ
    voice.json             このキャラクターで選んだ声
    audio/                 返事や相づちの WAV クリップ
    clips/                 アプリ用に事前に作った固定文の WAV
    tts-settings.json      音声合成ワーカーへ渡す設定
    tts.log / stt.log      worker の標準エラーログ
    kept/<時刻>/           「会話の記録をリセット」で保管した記録（state.json、log.jsonl、kept.json）。戻すと元の場所へ帰る
```

「会話の記録をリセット」(`POST /api/v1/memory/record/clear`、`History.clear`) は、いまのキャラクターの `state.json` (最近の往復と要約) と `log.jsonl` (画面の吹き出し) を `kept/<時刻>/` へ移し、会話を空から始める。消さないので、`GET /api/v1/memory/kept` の一覧から `POST /api/v1/memory/kept/<id>/restore` で戻せる (そのときの記録は入れ替わりにバックアップへ移る)。ほかのキャラクターの会話、プロファイル (`SOUL.md`・`MEMORY.md`)、`shared/` の依頼のリストは触らない。前からある `conversation/reset` (Web の画面の「新しい会話」) は、`state.json` だけを `state-<時刻>.json` に残し、`log.jsonl` には区切りの行を足す (記録の画面には前の会話も続けて出る)。

0.3.9 以前は `shared/` の中身が既定キャラクターのフォルダーにあったため、起動時に `companion_shared.move()` が 1 回だけ `shared/` へ移動する。

なお、会話の本体と依頼のリストを SQLite (FTS5) に移す構成は 0.5 以降の予定で、0.4.0 では上のファイル配置が正です。

### キャラクターのプロファイル (`<profiles>/`)

```text
<profiles>/
  RULES.md                 全キャラクター共通の話し方・知らないこと・依頼の規則
  HOUSE.md                 この環境でできること
  <character_id>/
    character.yaml         名前、呼びかけ方、声、相づち、固定返事、サンプリング設定
    SOUL.md                人柄と口調、話し方の例、RULES.md に差し込む文
    MEMORY.md              このキャラクターの記憶(0.4.0 では空ファイルとして用意)
```

`character_files.assemble()` は、`SOUL.md` の冒頭、`RULES.md`、`HOUSE.md`、`SOUL.md` の残りの節 (`# 決まりの差し込み` を除く) の順につないで LLM への `system` 文を作る。0.4.0 では旧形式の単一ファイル `<id>.yaml` (`system` を中に持つ) も引き続き読める。

## Windows アプリとの API

### サーバー側 (`hearthside.desk` と API の仕様)

- `hearthside.desk.Desk`: 常駐クライアント向けの処理 (呼びかけ待ちの間の呼びかけ判定 `wake`、GPU 起動または即答 `summon`、マイク停止時の `rest`、SSE 配信 `now`、固定文の音声を先に作っておく `Clips`、共有設定 `settings` / `set_times`)。
- `hearthside.desk.routes`: FastAPI アプリへ `/api/v1/` の API を登録する (`hearthside.companion_routes.route` を使用)。
- API の仕様ファイル: `contract/hearthside-api-v1.json` ([contract/README.md](../contract/README.md))。
  - `desk.routes` が提供するのは Windows アプリ向けの 17 の API (`device/*`、`events`、`memory/record`、`memory/record/clear`、`memory/kept`、`character`、`settings`、`settings/place`、`timers/*`)。
  - 残りの会話 (`conversation/*`) ・依頼 (`errands/*`) ・キャラクター一覧 (`characters`) ・声 (`voices`、`voice`) の API は `hearthside.api.routes` が提供する。スコープ (`generate`・`companion`・`tasks`) は `Auth.need(*scopes)` で確認する。
  - 組み込み先のサーバーは、2 つの `routes()` を自分の FastAPI の app に登録する。

### Windows アプリ側 (`clients/desktop-tauri/`、`clients/desktop/`)

Windows アプリは 3 層に分かれている ([clients/desktop-tauri/README.md](../clients/desktop-tauri/README.md))。中核部分と画面は、0.4.18 までの Electron 版と同じファイルを使う。

| 層 | 場所 | 役割 |
|---|---|---|
| 中核部分 | `clients/desktop/src/core/` | Tauri にも Electron にも依存しないモジュール (`api.mjs`、`brain.mjs`、`calls.mjs`、`chat.mjs`、`ears.mjs`、`finish.mjs`、`player.mjs`、`remote.mjs`、`voiced.mjs`、`devices.mjs`、`counts.mjs`、`wave.mjs`) |
| 本体 (Rust) | `clients/desktop-tauri/src/`、`clients/desktop-tauri/rules/` | トレイ、通知、ロック・スリープ監視、DPAPI トークン保管、`house.json` の読み込み、前のバージョンからの引き継ぎ、サーバーとの通信、呼べる API の制限、ログ。画面との間は `clients/desktop-tauri/host/host.mjs` がつなぐ |
| Electron 版のメインプロセス | `clients/desktop/src/main/` | トレイ、通知、ロック・スリープ監視、DPAPI トークン保管 (`store.mjs`)、既定値と `house.json` の合成 (`defaults.mjs`、`house.mjs`)、前フォルダー引き継ぎ (`carry.mjs`)、IPC 検証 (`rules.mjs`、`preload.cjs`)、ログ (`log.mjs`) |
| 画面 | `clients/desktop/src/ui/` | 小さいウィンドウ・大きいウィンドウ・設定画面 (`index.html`、`panel.mjs`、`full.mjs`)、マイク収録 (`capture-worklet.js`)、クライアント側 Silero VAD (`vad-worker.mjs`) |

サーバーとの通信は、すべて本体を通して行う。画面はトークンを受け取らず、ネットワークにも直接はつながらない。画面が呼べる API は `clients/desktop/src/core/calls.mjs` の表を正本にし、Tauri 版では Rust の側がメソッド、パス、大きさを調べる。Electron 版では `remote.mjs` と `rules.mjs` が、呼び出し名と引数を同じ表で調べる。
