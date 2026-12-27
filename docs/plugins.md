# 差し替え用インターフェースとワーカーのプロトコル

hearthside のサーバーは、実行環境や周辺プログラムへの依存を `hearthside.companion_ports` の 6 つの差し替え用インターフェースと、LLM・音声合成・音声認識の Protocol、そして標準入出力の JSON 行プロトコルに閉じ込めています。この文書では、実装に合わせた型・関数名・プロトコルをまとめます。

## 差し替え用インターフェース (`hearthside.companion_ports`)

`Companion` や `Desk` は、利用者の環境をまとめた `House` 1 つを受け取ります。`House` が持つ 6 つのインターフェースは `PORTS = ("places", "gate", "voices", "launcher", "status", "auth")` です。

```python
House(
    places: Places,
    gate: Gate | None = None,        # 省略時は NothingGate()
    voices: Voices | None = None,    # 省略時は NoVoices()
    launcher: Launcher | None = None,# 省略時は Children()
    status: Status | None = None,    # 省略時は None
    auth: Auth | None = None,        # 省略時は None
    **more,
)
```

### `Places`

データの保存先と設定を返すインターフェースです。既定値は `hearthside.companion.defaults` が持つため、`settings()` は設定ファイルに書かれた値だけを返します。

| 属性・メソッド | 役割と戻り値 |
|---|---|
| `root: str` | 相対パス (`profiles` やプロファイル内のパス) を解決する基準ディレクトリ |
| `profiles: str` | キャラクターのプロファイルフォルダー (`root` からの相対パスまたは絶対パス) |
| `data() -> str` | データディレクトリのパス (`<data>/companion/...` を作る親) |
| `settings(section: str) -> dict` | `"companion"` または `"desk"` の設定辞書 (書き換え可能な元の辞書) |
| `llm() -> dict` | `{"url": "<OpenAI 互換サーバーのベース URL>", "load_timeout_seconds": <秒>}` |
| `voice() -> dict` | `{"irodori_repo": "...", "irodori_checkpoint": "...", "irodori_env": {...}}` |
| `voice_worker() -> list` | `[companion] tts_worker` が空のときに使う音声合成ワーカーコマンド (文字列リスト) |

### `Gate` と `Guard` (GPU の排他制御)

GPU の排他制御、待ち行列、会話中に重い CPU 処理を抑える合図、LLM モデルのロード管理を担います。GPU を共有しない単体構成では同梱の `NothingGate` を使います。

| 属性・メソッド (`Gate`) | 役割と戻り値 |
|---|---|
| `Busy: type` | GPU 使用中を示す例外クラス (`GpuBusy` またはそのサブクラス。`.holder` 属性を持つ) |
| `guard: Guard \| None` | 待ち行列のインターフェース。`None` のときは固定の無通信時間 (`idle_stop_minutes`) で停止する |
| `holder() -> dict \| None` | 現在の GPU 保持者 (`{"owner": "...", "since": "..."}`)、空いていれば `None` |
| `waiting() -> Any` | GPU の空き待ちがあるとき真になる値 (同梱 `NothingGate` は `[]`) |
| `ours(holder: dict \| None) -> bool` | その保持者が会話エンジン自身の音声合成ワーカーかどうか |
| `who(holder: dict \| None) -> str` | 保持者を画面・音声向けの日本語にした文字列 |
| `busy() -> str \| None` | 別のジョブが GPU を使っていて起動できないときの理由文、空いていれば `None` |
| `before_start() -> Any` | 起動前に空きを作るためのコンテキストマネージャ (`NothingGate` は `nullcontext()`) |
| `wrap(command: list, job: str, wait: int, parts: tuple) -> list` | GPU を確保して `command` を実行するラッパーコマンドを返す。`parts` が空なら `command` をそのまま返す |
| `factor(busy: bool, now: float \| None = None) -> None` | 会話中かどうかを伝え、会話中はほかの重い CPU 処理を控えさせる (`FACTOR_EVERY = 10` 秒ごと) |
| `running() -> list` | 現在ロードされている LLM モデル名の一覧 |
| `load(model: str) -> None` | 指定モデルのロードを促す |
| `unload(model: str) -> None` | 指定モデルのアンロードを促す |
| `at_work(model: str) -> str \| None` | `model` 以外のモデルが GPU で生成中ならその名前、なければ `None` |

`Guard` を持つ `Gate` では次の 4 メソッドを実装します。

| メソッド (`Guard`) | 役割と戻り値 |
|---|---|
| `someone_waits() -> bool` | GPU の待ち行列に別ジョブがいるか |
| `view() -> dict \| None` | 画面に表示する待ち行列の状態 |
| `can_preempt() -> tuple` | `(いま譲ってと頼めるか: bool, 何秒待てばよいか: int \| float)` |
| `preempt() -> bool` | 保持者に停止の合図を送れたか |

`Voice.take()` は `gpu_parts(tts_server=True, llm_server=self.with_llm)` でサーバー側の GPU 使用部品 (`("tts", "llm")` または `("tts",)`) を組み立て、`gate.wrap([*worker, settings_file], character_id, wait, parts)` に渡します。ラッパーが「GPU が埋まっていて確保できない」と判断して終了コード `75` (`EX_TEMPFAIL`) で終了すると、`Voice.take()` は `gate.Busy(gate.holder())` を送出します。

### `Voices`

参照音声と、latent (音声コーデックの中間表現) で保存した声の一覧、EQ と latent の読み込み設定 (`reading`) の検証、WAV 結合を担います。同梱の `NoVoices` はキャラクター自身の説明文ボイスのみを扱い、EQ 検証は `voice_worker.eq_check.check_eq`、latent の読み込み設定の検証は `voice_worker.latent_ref.check_reading` に委譲します。

| メソッド (`Voices`) | 役割と戻り値 |
|---|---|
| `list(private_ok: bool = True, latent: bool = False) -> list` | 選べる声の辞書一覧 (`name`、`source`、`private` などを含む)。`private_ok=False` では利用者が保存した非公開の声を除く |
| `info(name: str) -> dict \| None` | 指定名の声の情報、無ければ `None` |
| `path(name: str, private_ok: bool = True, latent: bool = False) -> Any` | 参照ファイルパスまたは `Latent`、無ければ `None` |
| `latent(path: str, reading: dict) -> Any` | latent のファイルパスと読み込み設定をまとめた `Latent(path, reading)` を返す |
| `key(ref: Any) -> str` | 先に作っておく音声のキャッシュキーに使う文字列 (読み込み設定の違いも区別する) |
| `file_key(ref: Any) -> str` | 通常ファイルの場合も更新時刻を含めたキャッシュキー |
| `check_eq(eq: list) -> list` | プロファイルの `eq` を検証して正規化。不正なら `ValueError` |
| `check_reading(reading: dict) -> dict` | latent の読み込み設定 (`cfg_guidance_mode` は `independent` か `alternating`、`rescale_k` と `rescale_sigma` は 2 つ一緒に指定。どれも省略可) を検証。不正なら `ValueError` |
| `join(files: list, out: str, gap_ms: int) -> None` | 複数の WAV ファイルを `gap_ms` ミリ秒の無音を挟んで 1 本の WAV へ結合 |

### `Launcher`

音声合成 (`"voice"`) と音声認識 (`"ears"`) のワーカープロセスの起動コマンド変換と停止を担います。同梱の `Children` はコマンドをそのまま子プロセスとして起動し、停止時に `os.killpg(proc.pid, signal.SIGTERM)` を送ります。systemd の一時ユニットなどでメモリ上限や `CPUWeight` を付けたいときは、ここを差し替えます。

| メソッド (`Launcher`) | 役割と戻り値 |
|---|---|
| `command(part: str, command: list, *, label: str = "", env: dict \| None = None, memory: str \| None = None, cpu_weight: int \| None = None) -> list` | `part` は `"voice"` または `"ears"`。元の `command` を末尾に保つ起動コマンド列を返す |
| `stop(part: str, proc: subprocess.Popen \| None = None) -> None` | 自分で終わらなかったワーカーを止める。すでに終了済みのプロセスを渡しても失敗しないこと |

### `Status`

組み込み先のサーバー自身の状態 (ディスク、メモリ、GPU、稼働状況など) を音声で答えるための、任意のインターフェースです (`None` でも動作します)。

| メソッド (`Status`) | 役割と戻り値 |
|---|---|
| `__call__() -> dict \| None` | サーバーの状態の辞書を返す。取得できなければ `None` |
| `kind(text: str) -> str \| None` | 発言がサーバーの状態を尋ねていれば種別名、そうでなければ `None` |
| `answer(kind: str, state: dict) -> str` | 声で読み上げる返答文 |

### `Auth`

`hearthside.desk.routes` と `hearthside.api.routes` が FastAPI の依存関係として使う、認証のインターフェースです。

| 属性 (`Auth`) | 役割 |
|---|---|
| `client: Callable` | FastAPI の `Depends` に渡す関数。認証成功時は `.name`、`.private_voices`、`.scopes` を持つオブジェクトを返し、拒否時は HTTP 例外を送出 |
| `owner: Callable` | `(client) -> bool`。オーナー自身の画面かどうかを返す (`settings/place` などの保護に使用) |
| `need: Callable` (任意) | `(*scopes) -> 依存関係`。そのどれかのスコープ (`.scopes`) を持つ利用者だけを通す、`client` と同じ形の関数を返す。会話の API (`hearthside.api.routes`) が使う。なければ、どの API も `client` で確認する |

### 適合試験 (`hearthside.testing.contracts`)

自分の実装が hearthside の前提を満たしているかは、`hearthside.testing.contracts` の Mixin (`GateContract`、`PlacesContract`、`VoicesContract`、`LauncherContract`) で確かめられます。

```python
import unittest
from hearthside.testing.contracts import GateContract


class MyGateTest(GateContract, unittest.TestCase):
    def gate(self):
        return MyHouseGate()
```

## LLM・音声合成・音声認識の Protocol

`Companion` の内部では、LLM・音声合成・音声認識の 3 つも Python の `Protocol` として切っています。

- LLM: `hearthside.companion.llm.LanguageModel`
  - `stream(body, stop=None)`: `("delta", text)` を順次 yield し、最後に `("end", {"usage", "timings", "finish"})` を yield
  - `complete(body, timeout=None) -> tuple[str, dict]`: 非ストリーミングで `(text, usage)` を返す
  - `classify(body, timeout) -> str`: 短い判定テキストを返す
  - `upstream(model, path, body) -> dict`: `llama-server` 固有の先読みエンドポイントを呼ぶ
- 音声合成: `hearthside.companion.voice.SpeechSynthesis`
  - `speak(text, out, seed, ref=None, steps=None) -> dict`
- 音声認識: `hearthside.companion.ears.SpeechRecognition`
  - 属性 `lock: threading.Lock`、`last_used: float`、`load_s: float | None`
  - `alive() -> bool`、`start() -> None`、`stop() -> None`、`transcribe(pcm, rate=16000, prompt="", early=False, keywords="", pad_s=None) -> dict`、`drop_early() -> None`

## 音声合成ワーカーの規則

`Voice` (`server/hearthside/companion/voice.py`) は、`[companion] tts_worker` (空なら `places.voice_worker()`) の末尾に設定 JSON ファイルのパス (`tts-settings.json`、権限 600) を付けて起動します。同梱の実装は `companion_tts.py`、`companion_tts_mf.py`、`companion_tts_chibi.py` (速い声。設定 JSON の前に、声の JSON のパスも受け取る) で、そのファイルのパスが `hearthside.voice_worker.TTS`、`TTS_MF`、`TTS_CHIBI` に入っています (Python から `[sys.executable, TTS]` のように、コマンドの一部として使います)。

### 設定 JSON (`tts-settings.json`)

```json
{
  "repo": "/path/to/irodori-repo",
  "checkpoint": "/path/to/checkpoint",
  "precision": "fp32",
  "num_steps": 40,
  "codec_device": "cpu",
  "voice_caption": "...",
  "style_caption": "...",
  "lock_text": "...",
  "lock_file": "/path/to/voice-<hash>.wav",
  "seed": 7,
  "ref_seconds": 15.0
}
```

### 標準入出力プロトコル (JSON 行)

標準出力には 1 行 1 JSON オブジェクトだけを出し、モデルのログはすべて標準エラーへ出します。

1. 起動直後 (GPU を確保し終えた段階)、worker -> サーバー:
   ```json
   {"holding": true}
   ```
   GPU を確保できず終了コード `75` で抜けた場合、サーバーは `Gate.Busy` として扱います。
2. モデル読み込み指示、サーバー -> worker -> サーバー:
   ```json
   {"cmd": "load"}
   ```
   ```json
   {"ready": true, "load_s": 9.1, "voice_s": 1.2}
   ```
3. 音声合成、サーバー -> worker -> サーバー:
   ```json
   {"cmd": "speak", "text": "こんにちは。", "out": "/path/to/1-0.wav", "seed": 7, "duration_scale": 1.0, "eq": [], "ref": "/path/to/ref.wav", "reading": {}, "num_steps": 24}
   ```
   `duration_scale`、`eq`、`ref`、`reading`、`num_steps` は必要なときだけ付きます。worker は指定の `out` に WAV を書いて返します。
   ```json
   {"ok": true, "out": "/path/to/1-0.wav", "seconds": 1.8, "synth_s": 0.4}
   ```
   失敗時は `{"ok": false, "error": "理由"}`。
4. キャラクター切り替え (既定エンジンで `tts_worker` が空のとき)、サーバー -> worker -> サーバー:
   ```json
   {"cmd": "character", "voice_caption": "...", "style_caption": "...", "lock_text": "...", "lock_file": "/path/to/voice-<hash>.wav", "seed": 11}
   ```
   ```json
   {"ok": true, "voice_s": 1.2}
   ```
5. 終了: サーバーが worker の標準入力を閉じると、worker は終了します。

説明文からの声作成に対応しないエンジン (Irodori v5 MF など) を使う場合は、`tts_needs_ref` を `True` にします (`[companion]` は `Places.settings("companion")` が返す設定のこと。[docs/house-config.md](house-config.md) 参照)。試験用の最小 worker は `fake_companion_tts.py` で、そのパスは `hearthside.testing.SILENT` です。

## 音声認識ワーカーの規則

`Stt` (`server/hearthside/companion/ears.py`) は、既定で次のコマンドを `Launcher.command("ears", ...)` 経由で起動します (`SPEECH_MODEL_DIR` と `SPEECH_NO_UPDATE_CHECK=1` を環境変数に渡します)。

```text
<stt_exe> worker <stt_model> --device <stt_device> --threads <stt_threads>
```

通信は `speech.cpp` の worker プロトコル 4 (標準入出力の JSON 行) に従います。入力音声は 16 kHz モノラル 16-bit リトルエンディアン PCM です。

1. 起動完了、worker -> サーバー:
   ```json
   {"type": "ready"}
   ```
2. 音声送信 (2 秒単位のチャンクに分割して base64)、サーバー -> worker:
   ```json
   {"type": "chunk", "id": "l1", "seq": 0, "pcm": "<base64>"}
   ```
3. 文字起こし要求、サーバー -> worker:
   ```json
   {"type": "transcribe", "id": "l1", "sample_rate": 16000, "language": "ja", "prompt": "..."}
   ```
   `[companion] stt_hint_as` が `"prompt"` なら `prompt`、`"keywords"` なら `keywords` が付き、`stt_options` の内容もマージされます。
4. 応答、worker -> サーバー:
   - 完了: `{"type": "end", "id": "l1", "text": "認識した文"}`
   - 中断: `{"type": "cancelled", "id": "l1"}`
   - 失敗: `{"type": "error", "id": "l1", "error": {"message": "理由"}}`
5. 先行認識の中断、サーバー -> worker:
   新しい要求が来たとき、前の先行認識 (`early`) の要求が走っていれば `{"type": "cancel", "id": "l1"}` を送ります。
6. 終了: サーバーが標準入力を閉じると、worker は終了します。

試験用の最小 worker は `fake_stt_worker.py` で、そのパスは `hearthside.testing.EARS` です。

## 外部エージェントの部品 (`hearthside.worker`)

外部エージェントは会話サーバーとは別プロセスで動き、API 経由で依頼のリストを読み書きします。

### 外部エージェントの CLI (`hearthside-errands`)

実体は `hearthside.worker.cli` です。

| コマンド | 動作 |
|---|---|
| `hearthside-errands list` | 引き受け待ち (`written`) の依頼と、オーナーの答えが届いた依頼 (`back`) を一覧表示 (引き受け ID は出ない) |
| `hearthside-errands show <ID>` | 1 件の詳細を表示 (引き受けない) |
| `hearthside-errands take <ID>` | 引き受けて、引き受け ID (`<ID>.<claim>`) を出力 |
| `hearthside-errands beat <引き受けID>` | 進行中の生存報告 (30 分連絡がないと一覧に戻るため 20 分ごとに送る) |
| `hearthside-errands done <引き受けID> --summary <文> [--result-file <F>] [--file <G> ...]` | 完了を書き戻す (`--summary` は声で伝える 1〜2 文、160 字まで) |
| `hearthside-errands failed <引き受けID> --summary <文> [--result-file <F>]` | 失敗を書き戻す |
| `hearthside-errands handed <引き受けID> --summary <文> [--result-file <F>] [--file <G> ...]` | 別のエージェントやサービスに渡したことを記録 |
| `hearthside-errands ask <引き受けID> --what <文> [--kind light] [--result-file <F>]` | 処理を止めてオーナーの確認待ち (`asking`) にする |
| `hearthside-errands waiting [--older <秒>]` | 待ち件があれば終了 0、無ければ 1 |

- `--result-file` は結果の本文、`--file` は付ける成果物です。`--result-file -` で標準入力から本文を読めます。
- 終了コード `3` は「引き受けられない、またはすでに自分の件ではない」を示します。
- トークンファイルは権限 `600` が必須です (グループ・他人に権限があると起動を拒否します)。

### 監視プロセス (`hearthside-errands-watch`) と `waker`

実体は `hearthside.worker.watch` です。`errands.json` の更新時刻 (1 秒周期) と 60 秒ごとの API 確認を見て、未処理の件があれば、設定した `waker` を呼びます。

- `waker` の規則:
  - 環境変数 `ERRANDS_WAKER` または `ERRANDS_HOUSE` の JSON 内の `"waker"` で指定します。
  - Python モジュール名、または `.py` ファイルのパス (相対パスなら `ERRANDS_HOUSE` の JSON ファイルからの相対) を指定できます。
  - そのモジュールに引数なしの関数 `wake()` を実装します。成功時は `None` (または偽の値)、失敗時は理由の文字列を返します。
- 再試行と間隔:
  - `wake()` が失敗したときは 15・30・60・120・300 秒のバックオフで再試行します。
  - 起動しても引き受けられないままの依頼は、10 分・40 分・160 分と間隔を広げて再度起動します。

### 外部エージェントが読む環境変数と設定 JSON

| 環境変数 | `ERRANDS_HOUSE` の JSON キー | 既定値 | 用途 |
|---|---|---|---|
| `ERRANDS_URL` | `"url"` | `http://127.0.0.1:8395` (`hearthside serve` の既定) | サーバーのベース URL |
| `ERRANDS_HOUSE` | (JSON ファイル自身) | 空 | 環境ごとの設定 JSON のパス |
| `ERRANDS_TOKEN_FILE` | `"token"` | `~/.config/hearthside/worker.token` | 外部エージェントのトークンのファイル (権限 600) |
| `ERRANDS_WAKER` | `"waker"` | 空 | `wake()` を持つモジュールまたは `.py` ファイル |
| `ERRANDS_FILES` | `"files"` | 空 | 更新時刻を監視する `errands.json` の glob |
| `ERRANDS_STATE` | `"state"` | `~/.local/state/hearthside/woken.json` | 起動した履歴の保存先 |

具体的な設定例は [docs/house-config.md](house-config.md) を参照してください。
