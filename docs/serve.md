# サーバーの設定と起動 (hearthside serve)

`hearthside serve` は、1 つの設定ファイルからサーバーを組み立てて起動します。会話エンジン、API、管理画面、トークンの認証、タイマーを備え、使っていない音声合成と音声認識のプロセスは自動で止めます。自分のサーバーに hearthside を組み込む使い方は [house-config.md](house-config.md) にあります。

## 最小の手順

```sh
mkdir -p ~/.config/hearthside
cp examples/serve/config.toml ~/.config/hearthside/config.toml   # profiles を "profiles" にし、LLM などを自分の環境に合わせて書き換える
cp -R examples/house/profiles ~/.config/hearthside/profiles       # キャラクター
hearthside check                                                 # 設定とキャラクターを読めるか (サーバーは起動しない)
hearthside token add pc --private-voices                         # Windows アプリのトークン。表示は 1 回だけ
hearthside serve                                                 # 127.0.0.1:8395 で待ち受ける
```

`scripts/install.sh` を使ったときは、`config.toml` とキャラクターが置かれているので、コピーは要りません。

`--config F` で別のファイルを指定できます。指定がなければ環境変数 `HEARTHSIDE_CONFIG`、それもなければ `~/.config/hearthside/config.toml` を読みます。

動いているサーバーの動作確認には `python3 scripts/smoke-test.py --url http://127.0.0.1:8395 --token-file <トークンのファイル>` を使います。

## 接続のしかた

Tailscale は必須ではありません。

- **同じ PC から**: 追加の設定は不要です。`http://127.0.0.1:8395` にトークンで接続します。
- **別のマシンから**: サーバーの前段に HTTPS のリバースプロキシ (Caddy、nginx、`tailscale serve` など) を置き、トークンで接続します。Caddy の設定例は「別のマシンから接続する」にあります。
- **ログイン名で管理画面に入る**: `tailscale serve` を使う人向けの任意の機能です。使わなければ、設定は不要です。

## 設定ファイル

TOML で書きます。書かない項目は既定値になります。相対パスは、設定ファイルのあるフォルダーからのパスです。

`~` をホームディレクトリに置き換えるのは、`[server]` と `[auth]` のパス、`irodori_repo`、`[parts]` の `token_file` だけです。`stt_exe`、`stt_model`、`irodori_checkpoint`、`irodori_env` と、`worker` のコマンドの中では置き換えないので、絶対パスで書いてください。

| セクション | キー | 既定値 | 意味 |
|---|---|---|---|
| `[server]` | `listen` | `"127.0.0.1:8395"` | 待ち受けるアドレス (`host:port`。IPv6 は `[::1]:8395`) |
| | `allow_remote` | `false` | `true` のときだけ、127.0.0.1 以外のアドレス (`0.0.0.0` など) で待ち受けられる |
| | `data` | `"~/.local/share/hearthside"` | 利用者のデータ (会話、要約、依頼、トークン) の保存先 |
| | `profiles` | `"profiles"` | キャラクターのフォルダー |
| | `page` | `true` | 管理画面を `/` に出す |
| | `tokens` | `<data>/tokens.json` | トークンのハッシュを保存するファイル |
| `[auth]` | `logins` | `<data>/logins.json` | オーナーのログイン名のファイル (`hearthside login add`)。1 つもなければ、ログイン名のヘッダーは使わない |
| | `owner_logins` | `[]` | 設定に直接書くオーナーのログイン名。ふつうは上のファイルを使う |
| | `login_header` | `"Tailscale-User-Login"` | リバースプロキシがログイン名を入れるヘッダー |
| | `login_header_uids` | `[0]` | そのヘッダーを信頼するプロセスのユーザー ID (tailscaled は root なので 0) |
| | `origins` | `[]` | 管理画面の URL (`"https://home.example.net:8395"`)。変更のリクエストは、Origin がこれか、リクエスト先と同じホストのときだけ受け付ける |
| `[llm]` | `url` | `"http://127.0.0.1:8080"` | OpenAI 互換サーバーの URL (`/v1` の手前まで)。API キーには対応していない |
| | `load_timeout_seconds` | `30` | LLM サーバーの応答を待つ秒数。最初のリクエストでモデルを読み込むサーバー (Ollama など) では、読み込みにかかる時間より長くする |
| `[voice]` | `worker` | なし | 音声合成ワーカーのコマンド (プロトコルは [plugins.md](plugins.md)) |
| | `irodori_repo`、`irodori_checkpoint`、`irodori_env` | なし | `worker` がないときに使う Irodori-TTS の場所。`<irodori_repo>/.venv/bin/python` で同梱のワーカーを動かす |
| `[ears]` | `worker` | なし | 音声認識ワーカーのコマンド。ないときは `[companion]` の `stt_exe` と `stt_model` (speech.cpp) を使う |
| `[companion]` | | `hearthside.companion.defaults` | 会話エンジンの設定 (LLM のモデル名、キャラクター、音声認識、相づちなど) |
| | `tts_codec_device` | `"cpu"` | Irodori-TTS の音声コーデックを動かす場所。`"cuda"` にすると速くなり、GPU のメモリを多く使う ([models.md](models.md)) |
| `[desk]` | | | Windows アプリ向けの API の設定 |
| `[parts]`、`[use]` | | | 部品の配置と切り替え ([house-config.md](house-config.md) の「部品の配置」) |
| `[house]` | `gate`、`voices`、`launcher`、`status`、`auth` | 同梱の実装 | 自作の部品を `"モジュール:名前"` で指定する。設定 (`Config`) を受け取り、部品を返す関数 |
| | `house` | なし | 上の 5 つをまとめて作る関数。設定を受け取り、`companion_ports.House` を返す |
| | `routes` | なし | API を足す関数。`(app, server)` を受け取り、hearthside の API を登録した後に呼ばれる |
| | `paths` | `[]` | 上のモジュールを探すフォルダー |

コマンドの中の `{python}` は hearthside を動かしている Python、`{TTS}` は Irodori-TTS v5 用、`{TTS_MF}` は speech.cpp で動かす Irodori-TTS v5 MF 用の、同梱の音声合成ワーカーのファイルに置き換わります。知らないセクションがあると、書き間違いに気づけるよう、起動せずにエラーを出します。

設定ファイルには、トークンもパスワードも書きません。トークンは別のファイルに、ハッシュだけを保存します。

## インターネットに公開しない

既定では 127.0.0.1 だけで待ち受けます。`0.0.0.0` や LAN のアドレスを書くと、`allow_remote = true` がない限り起動しません。

アクセスログは書きません。ログに出るのは、起動と停止、会話の開始や所要時間などの短い記録だけで、話した言葉、返事、トークンは書きません。

## 別のマシンから接続する

サーバーの待ち受けは 127.0.0.1 のままにして、同じマシンに HTTPS のリバースプロキシを 1 つ置きます。公開する範囲は、LAN や VPN などのプライベートネットワークの中だけにします。

Caddy の最小の設定 (`Caddyfile`) は次のとおりです。ホスト名、アドレス、証明書のパスは、自分の環境に合わせて書き換えます。

```caddyfile
{
	auto_https disable_redirects
}

https://home.example.net:8443 {
	bind 192.0.2.10
	tls /etc/caddy/home.crt /etc/caddy/home.key
	reverse_proxy 127.0.0.1:8395 {
		header_up -Tailscale-User-Login
	}
}
```

- `bind` には、LAN か VPN のアドレスを書きます。省くと、すべてのアドレスで待ち受けます。
- `tls` には、ホスト名に合う証明書と秘密鍵のファイルを書きます。Windows アプリから接続するなら、公開の認証局が発行した証明書を使ってください。自己署名の証明書では、その証明書を Windows の「信頼されたルート証明機関」に登録しない限り接続できません。
- `header_up -Tailscale-User-Login` は、クライアントが送ってきたログイン名のヘッダーを消す設定です。`tailscale serve` 以外のリバースプロキシでは、必ずこのヘッダーを消してください (`login_header` を変えたときは、その名前のヘッダー)。
- `auto_https disable_redirects` は、HTTP から HTTPS への転送のために 80 番ポートで待ち受けるのを止めます。

接続先の URL は `https://home.example.net:8443` です。Windows アプリには `client` のトークンを、管理画面には `owner` のトークンを入れます。返事とイベントは HTTP のストリーミング (Server-Sent Events) で届きます。WebSocket は使っていません。

`tailscale serve` を使うときのコマンドは、「ログイン名で管理画面に入る」にあります。その場合も、アプリはトークンで接続します。

## トークン

| 役割 | 使えるもの (スコープ) | 使う人 |
|---|---|---|
| `owner` | `companion`、`generate`、`tasks`、保存した声 | オーナーの管理画面 |
| `client` | `companion` | Windows アプリなどの端末 (既定) |
| `page` | `generate` | 自作の Web 画面 |
| `worker` | `tasks` | 依頼を実行する外部エージェント (`hearthside-errands`) |

```sh
hearthside token add pc --private-voices        # client。返事の音声を受け取る端末に付ける
hearthside token add me --role owner
hearthside token add errands --role worker
hearthside token add desk-pc --private-voices --answers   # 依頼の確認にアプリの中で答えられる端末
hearthside token answers pc on                  # --answers の権限を後から付ける・外す (on / off)。トークンは変わらない
hearthside token list                           # 名前、役割、権限、作成日時 (トークンは表示しない)
hearthside token remove pc                      # 次のリクエストから 401 になる
```

- **`--private-voices`**: 会話の返事の音声と、利用者が保存した声を使える権限です。`client` のトークンにこれがないと、返事の文は届きますが、音声の取得は 404 になります。オーナー本人の端末には付けてください。
- **`--answers`** (`client` だけ): 依頼の実行前の確認 (送信や購入の前の「実行してよいですか？」) に、その端末のアプリで「はい」「中止」と答えられます。付けない端末では、管理画面で答えます。オーナー本人の端末にだけ付けてください。どちらの場合も、取り消せない操作の確認には音声で答えられません (取り消せる軽い確認は別です。[worker.md](worker.md) の「確認の種類」)。
- トークンの表示は、作ったときの 1 回だけです。ファイル (権限 600) には SHA-256 のハッシュだけを保存するので、後から読み出せません。なくしたら消して作り直します。
- トークンの追加と削除は、次のリクエストから有効です。再起動は要りません。
- トークンがないか間違っていると 401、役割の権限が足りないと 403 です。エラーの形は `{"error": {"code", "message"}}` です。
- ほかのサーバーで作ったトークンは、ハッシュだけを移せます (`hearthside token import 名前 --role 役割 < ハッシュのファイル`。標準入力に SHA-256 の 16 進 64 文字)。
- `GET /api/v1/health` と `/vad/<名前>` (ブラウザー向けの公開ファイル) だけは、トークンなしで読めます。会話の内容は含みません。

## 管理画面

`/` に、オーナー用の管理画面が出ます。この画面では会話はできません。

- **依頼**: 一覧 (回答待ちが先)、確認への「はい」「中止」、取りやめ、一覧からの削除、結果のファイル (画像はその場で表示)。
- **記録**: 会話の記録を新しい順に読む。
- **設定**: キャラクター、呼びかけなしで聞き続ける秒数、使わないときに GPU を空けるまでの分数、相づち、天気の場所。

入り方は 2 つあります。ふつうはトークンを使います。

1. **トークン**: `owner` の役割のトークンを入力します。タブを閉じると消えます (sessionStorage)。
2. **ログイン名** (任意): `tailscale serve` を使うときだけの機能です。

### ログイン名で管理画面に入る (任意)

`tailscale serve` を前段に置くと、tailnet の利用者名が `Tailscale-User-Login` ヘッダーで届きます。登録したログイン名と一致すれば、トークンなしでオーナーとして入れます。

```sh
hearthside login add owner@example.com --config F   # <data>/logins.json (権限 600)。すぐ有効になる。list と remove もある
sudo tailscale serve --bg --https 8395 http://127.0.0.1:8395   # tailnet の中だけに公開する (funnel は使わない)
```

```toml
[auth]
origins = ["https://home.example.net:8395"]   # 管理画面の URL
```

登録していないログイン名と、利用者名のないタグ付きのマシンは、オーナーになりません。

ログイン名のヘッダーは誰でも書けるので、次の両方を満たすときだけ信頼します。

- 接続が同じマシンの中 (loopback) から来ている。
- 接続を開いたプロセスが `login_header_uids` のユーザーで動いている。Linux の `/proc/net/tcp` (IPv6 は `tcp6`) で調べ、はっきり確かめられないときは信頼しません。

そのため、同じマシンのほかのユーザーが同じヘッダーを送っても入れません (401 `untrusted_login`)。`Authorization: Bearer` があるときは、トークンだけで判断します。

**0.4.36 での変更**: 接続を開いたプロセスの確かめ方を直しました。0.4.35 以前では、同じマシンで信頼できないプログラムが動いているときに、ログイン名の判定を誤ることがありました。ログイン名を登録している場合は、更新を勧めます。登録していなければ、影響はありません。

ログイン名で入った画面からの変更 (GET 以外) には、`X-Hearthside-Request: 1` ヘッダーが必要です。Origin があるときは、`origins` かリクエスト先のホストと一致しなければなりません。どちらかを満たさないと 403 `csrf` になります。ほかのサイトが、オーナーのブラウザーを使って設定を変えることを防ぐためです。

### 画面の構成

画面は同梱の HTML・JavaScript・CSS だけでできていて、外部のファイルを読みません (CSP は `default-src 'none'`、フレームへの埋め込み禁止、キャッシュなし)。

## 自作の部品をつなぐ

GPU の排他制御、保存した声の一覧、ワーカーの起動方法、マシンの状態などを自分の実装に替えるときは、`[house]` に書きます。

```toml
[house]
paths = ["/opt/example-house"]
gate = "example_house.parts:Gate"          # Gate(cfg) -> companion_ports.Gate
voices = "example_house.parts:Voices"
```

インターフェースは [plugins.md](plugins.md) にあります。`auth` を書くと、トークンのファイルの代わりに、その認証を使います。

部品どうしが同じオブジェクトを使うとき (GPU の排他制御とマシンの状態が同じ情報を読むなど) は、`house` で `House` 全体を返します。`House` には、次の任意の関数も持たせられます。

| 名前 | 呼ばれるとき |
|---|---|
| `reserved()` | 端末が会話を始めてよいかを聞くとき。断る間は理由、よいときは `None` を返す |
| `may_start(c)` | クライアント `c` が会話を始める前。断るときは `hearthside.web.ApiError` を投げる |
| `relay(companion)` | 起動時に 1 回。`talk?to=relay` に答えるオブジェクト (返事の文を外部で作る仕組み) を返す |
| `started(server)`、`stopped(server)` | サーバーの起動後と停止時 |

`House` に `auth` がなければ、トークンのファイルの認証を使います。

```toml
[house]
paths = ["/opt/example-house"]
house = "example_house.unit:house"         # house(cfg) -> companion_ports.House
routes = "example_house.unit:routes"       # routes(app, server): 自作の API (server.companion と server.desk を使える)
```

## 止める

`Ctrl-C` か `SIGTERM` で止まります。開いているイベントの接続 (`/api/v1/events`) を閉じ、音声合成と音声認識のワーカーを止めてから終わります。
