# セキュリティ (Security)

English summary follows the Japanese text.

## 既定で守っていること

- **外部から接続できない**: サーバー (`hearthside serve`、既定 `127.0.0.1:8395`) も別のマシンに置く音声の部品のサーバー (`hearthside-part`、既定 `127.0.0.1:8401`) も、同じマシンからの接続だけを受け付けます。サーバーは、`0.0.0.0` や LAN のアドレスを書いても、`[server] allow_remote = true` がなければ起動しません。Docker の構成も、すべてのポートを `127.0.0.1` にだけ公開します。別のマシンから使うときは、プライベートネットワークの中に HTTPS のリバースプロキシ (Caddy、nginx、`tailscale serve` など) を置き、トークンで接続してください。Tailscale は必須ではありません。インターネットには公開しないでください。
- **サーバーにトークンを残さない**: サーバーが保存するのは SHA-256 のハッシュだけで (権限 600)、トークンの表示は作ったときの 1 回だけです。`hearthside-part` は、トークンのファイルを本人以外も読める状態だと起動しません。設定ファイルにはトークンではなく、ファイルのパスを書きます。Windows アプリは、トークンを Windows の DPAPI (Electron の safeStorage) で保存し、画面のプロセスには渡しません。
- **役割ごとの権限**: トークンの役割 (owner、client、page、worker) ごとに、呼べる API が決まっています (`contract/hearthside-api-v1.json` の `scopes`)。依頼の確認に Windows アプリから答えられるのは、オーナーが `--answers` を付けたトークンだけです。
- **ログイン名のヘッダーは、登録したときだけ使う**: `tailscale serve` を使う人向けの任意の機能です。`hearthside login add` か `owner_logins` でオーナーのログイン名を登録しなければ、ヘッダーは無視します。0.4.36 で、ヘッダーの送信元の確かめ方を直しました ([docs/serve.md](docs/serve.md) の「ログイン名で管理画面に入る」)。0.4.35 以前でログイン名を登録している場合は、更新を勧めます。
- **ログに会話を書かない**: アクセスログは書きません。録音は、文字にする間だけ権限 600 のファイルに置き、すぐ消します。ログに、トークン、話した言葉、返事は書きません。会話の記録そのものは、利用者のデータとしてサーバーのディスクに保存します (権限 600、暗号化なし)。
- **危ない操作を音声だけで進めない**: 送信、購入、予約、削除、設定の変更など、取り消せない依頼の確認には、画面で答える必要があります。音声の返事で進むのは、取り消せる軽い確認 (下書き、まとめ) だけです。確認を求めるのは、依頼を実行する外部エージェントの役目です ([docs/worker.md](docs/worker.md))。
- **モデルの取得を確認する**: `hearthside models fetch` は、URL、サイズ、保存先、ライセンスを表示して確認し、サイズと SHA-256 を検証してから保存します。zip は、中のファイルが保存先の外に出ないことを確かめて展開します。

## 脆弱性を見つけたら

公開の issue には書かず、リポジトリの所有者に非公開で連絡してください (GitHub の「Report a vulnerability」が使えるときは、それを使ってください)。バージョン (`hearthside version`)、再現の手順、影響の範囲を書いてください。修正が出るまで、内容を公開しないでください。

対象は最新のもの (`main` と最新のタグ) です。

---

## English summary

- **Listening**: the server (`127.0.0.1:8395`) and the parts (`127.0.0.1:8401`) listen on loopback by default. The server refuses any other address unless `[server] allow_remote = true`. Docker publishes every port on `127.0.0.1` only. To use it from other machines, put an HTTPS reverse proxy (Caddy, nginx, `tailscale serve`, ...) inside a private network in front and connect with a token; never expose it to the internet. Tailscale is not required.
- **Tokens**: the server stores only SHA-256 hashes (mode 600); a token is shown once when it is created. A part refuses to start unless its token file is readable by its owner only. Configuration files hold paths to token files, never tokens. The Windows app stores its token with DPAPI (Electron safeStorage) and never passes it to its renderer.
- **Scopes**: each token has a role (owner, client, page, worker) that decides which API paths it may call (`scopes` in `contract/hearthside-api-v1.json`).
- **Login-name header**: an optional feature for people who use `tailscale serve`. The header is ignored unless you register the owner's login name (`hearthside login add` or `owner_logins`). Version 0.4.36 corrects how the sender of the header is checked; if you registered a login name on 0.4.35 or earlier, please update.
- **Not logged**: no access log; recordings live in a mode-600 file only while they are transcribed; tokens, what was said and the replies are not logged. The conversation history itself is stored on the server's disk as user data (mode 600, not encrypted).
- **No risky action by voice alone**: confirmations for sending, buying, booking, deleting and changing settings must be answered on a screen. Asking for the confirmation is the external agent's job (`docs/worker.md`).
- **Model downloads**: `hearthside models fetch` shows the URL, size, destination and licence, asks, and verifies size and SHA-256 before a file is put in place.

To report a vulnerability, do not open a public issue: contact the repository owner privately (GitHub "Report a vulnerability" where available), with the version (`hearthside version`), how to reproduce it and its impact. The latest version (`main` and the newest tag) is supported.
