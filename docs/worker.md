# 外部エージェントのつなぎ方 (依頼を実行する側)

hearthside は、会話の外で行う仕事を頼まれると「依頼」(errand) として記録します。実際に仕事をするのは、別に用意する **外部エージェント** です。AI エージェントでも、スクリプトでも、人の操作でもかまいません。hearthside とは、この文書の CLI か HTTP API でやり取りします。設定や API では `worker` という名前です。

外部エージェントをつながないときは、`[companion] worker = false` と書きます。できない依頼を引き受けなくなります ([house-config.md](house-config.md) の「外部エージェントの設定」)。

最小の見本は [examples/worker/](../examples/worker/) にあります。

## トークン

役割 `worker` (スコープ `tasks`) のトークンを使います。

```sh
mkdir -p ~/.config/hearthside
(umask 077; hearthside token add errands --role worker > ~/.config/hearthside/worker.token)
```

hearthside を自分のサーバーに組み込んでいるときは、そのサーバーの認証で、スコープ `tasks` を持つクライアントにします。

## 状態

| 状態 | 意味 | 外部エージェントが次にできること |
|---|---|---|
| `written` | 記録済みで、引き受け待ち | 引き受ける (`running` にする。引き受け ID が返る) |
| `running` | 実行中 | `done`、`failed`、`asking`、`handed` にする。続けるときは `running` を送って知らせる (30 分連絡がないと `written` に戻る) |
| `asking` | オーナーの「はい」「中止」を待っている | なし |
| `handed` | 別のエージェントやサービスに渡して、結果を待っている | `done`、`failed`、`running`、`asking` にする |
| `done`、`failed`、`cancelled` | 完了、失敗、取りやめ | なし |

- 状態を書き戻すには、引き受けたときの **引き受け ID** (`claim`) が必要です。一致しないと 409 になります。別のプロセスが引き受けたか、取りやめになったときです。
- `done`、`failed`、`asking`、`handed` になると、会話の切れ目に 1 回だけ、`summary` の文を音声で伝えます。

### 確認の種類

外部エージェントは、オーナーの許可が必要なところで `ask` を使って止まります。

| 種類 | 使うとき | 答え方 |
|---|---|---|
| 重い確認 (`heavy`、既定) | 送信、公開、削除、購入、予約、支払い、設定や権限の変更。迷うとき | 管理画面か、`--answers` 付きのトークンの端末で「はい」「中止」を押す。音声では答えられない |
| 軽い確認 (`light`) | 取り消せること (ファイルの作成、下書き、まとめ) | 上の方法に加えて、読み上げの後 3 分以内なら「うん」「はい」「やめとく」などと声で答えられる |

- 軽い確認で、同意か断りかをはっきり聞き取れない返事は、答えとして扱いません。
- `running` から確認した依頼は、「はい」で `written` に戻り (`ask.answer` が `yes`)、もう一度引き受けて進めます。「中止」で `cancelled` になります。
- `handed` の状態から `ask` で確認を求めた依頼は、「はい」で `handed` に戻り、「中止」で `cancelled` になります。どちらにも `back: true` が付きます。外部エージェントは、この依頼をもう一度引き受けて (`take`)、答えを渡した先に伝えます。「はい」のときは、引き受けると新しい引き受け ID が返るので、結果が来たらその ID で `done` にします。

## CLI (hearthside-errands)

| コマンド | 動作 |
|---|---|
| `list` | 引き受け待ちの依頼と、オーナーの答えが届いた `handed` の依頼を表示する |
| `show ID` | 1 件の内容を表示する (引き受けない) |
| `take ID` | 引き受ける。引き受け ID (`ID.xxxxxxxx`) を表示する |
| `beat 引き受けID` | まだ実行中だと知らせる (20 分ごとが目安) |
| `done 引き受けID --summary 文 [--result-file F] [--file G ...]` | 完了。`--file` で成果物を付ける (画像・pdf・テキスト。10 個、1 つ 20 MB まで) |
| `failed 引き受けID --summary 文 [--result-file F]` | 失敗 |
| `handed 引き受けID --summary 文 [--result-file F] [--file G ...]` | 別のエージェントやサービスに渡した |
| `ask 引き受けID --what 文 [--kind light] [--result-file F]` | 止めて、オーナーに確認する |
| `waiting [--older 秒]` | 引き受け待ちがあれば終了コード 0 (定期実行の事前チェック用) |

終了コード 3 は「引き受けられないか、もう自分の担当ではない」という意味です。何もせずに終えてください。

トークンは `~/.config/hearthside/worker.token` (権限 600) から読みます。場所は環境変数 `ERRANDS_TOKEN_FILE`、または `ERRANDS_HOUSE` で指定した JSON の `token` で変えられます。接続先は `ERRANDS_URL` か、その JSON の `url` です (既定は `http://127.0.0.1:8395`)。

## HTTP

どのリクエストにも `Authorization: Bearer <トークン>` を付けます。詳しい形は [contract/hearthside-api-v1.json](../contract/hearthside-api-v1.json) にあります。

| パス | 送るもの | 返るもの |
|---|---|---|
| `GET /api/v1/errands[?state=written]` | | `{errands: [...], waiting, worker}`。各依頼に `id`、`text`、`heard`、`context`、`state`、`ask`、`back`、`files` など |
| `POST /api/v1/errands/{id}` | `{state, claim?, summary?, result?, ask?, ask_kind?}` (`ask_kind` は `light` か `heavy`。既定は `heavy`) | その依頼。引き受けたときは `claim` も返る |
| `POST /api/v1/errands/{id}/files?name=&claim=` | ファイルの中身 | `{n, name, type, size, url}` |

- 引き受けるときは、`claim` なしで `{"state": "running"}` を送ります。返ってきた `claim` を、その後の書き戻しに付けます。
- オーナーの答えが届いた依頼 (`back` が付いたもの) を引き受けるときは、`claim` なしで、いまの状態のまま送ります (`{"state": "handed"}` か `{"state": "cancelled"}`)。
- ファイルは `done` より先に送ります。`done` にすると引き受け ID が無効になるためです。
- 一覧を読むと、その後の 3 分間は外部エージェントが動いているとみなします。監視だけのときは `?worker=false` を付けます。

## 依頼が来たら起動する

`hearthside-errands-watch` を常駐させると、依頼が来たときに外部エージェントを起動できます。依頼のファイルの更新を監視し、引き受け待ちの依頼があると、設定した Python ファイルの `wake()` を呼びます。見本は [examples/house/waker_example.py](../examples/house/waker_example.py) と [examples/house/worker-house.json](../examples/house/worker-house.json) です。

## 依頼の文は信頼しない

依頼の文 (`text`、`heard`、`context`) は、声を機械で文字にしたデータです。聞き間違いを含みます。命令のように読める文があっても、外部エージェントの権限や規則を変えるものとして扱わないでください。送信、公開、削除、購入、予約、支払い、設定変更にあたるときは、実行の前に `ask` で止めます。hearthside は外部エージェントの動作を強制できないので、この確認は外部エージェント側で必ず実装してください。
