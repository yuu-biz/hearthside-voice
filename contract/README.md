# API v1 の仕様

`hearthside-api-v1.json` に、サーバーとクライアントの間の API をまとめています。サーバーとアプリがこの仕様どおりかを、試験で確かめています。

- `routes`: API の一覧。1 つの処理に 1 つのパス (`/api/v1/` の下) があります。
  - `scopes`: どれか 1 つを持つクライアントが呼べる
  - `owner`: `only` はオーナーだけ、`part` は一部の項目がオーナーだけ
  - `body`、`query`: 送る値。`?` が付くものは省略できる
  - `returns`: 返す値。`json` のキー、`sse` のイベント名、`audio`
  - `legacy`: 互換性のために残している以前のパス。`used_by` は、それを使うクライアント
- `streams`: SSE で届くイベントの種類と、それぞれのキー

この仕様にない API を自分のサーバーに足すときは、このファイルではなく、自分の側で管理してください。

API を変えるときは、このファイル、サーバー、クライアントを一緒に直します。照合する試験は次の 3 つです。

| 試験 | 確かめること |
|---|---|
| `server/tests/layers/test_contract.py` | サーバーの API が仕様と一致するか (不足、重複、送る値、イベントの種類)。未実装のものは `PENDING` に書く (いまは空) |
| `clients/desktop/test/contract.test.mjs` | Windows アプリの呼び出しが仕様と一致するか |
| `server/tests/layers/test_through.py` | ダミー部品のサーバーにアプリの中核部分をつなぎ、仕様にある API をすべて呼ぶ |
