# 外部エージェントの見本

`memo_worker.py` は、依頼を受け取って結果を返す最小のスクリプトです。hearthside の HTTP API だけを使うので、AI エージェントを呼ぶ処理に書き換えられます。API の説明は [docs/worker.md](../../docs/worker.md) にあります。

- 引き受け待ちの依頼を引き受け、依頼の文をメモ (`memo.md`) にして、ファイルを付けて完了にします。調べものや下書きなどの本物の処理は、ここに書きます。
- 送信、購入、予約、削除などと読める依頼は、確認 (`asking`) を出して止めます。オーナーが画面で「はい」を押すと一覧に戻り、次の実行で完了にします (見本なので、実際の送信などはしません)。
- 1 回の実行で、待っている依頼を処理して終わります。cron などで定期的に動かすか、監視プロセス (`hearthside-errands-watch`) から起動します。

```sh
(umask 077; hearthside token add errands --role worker > ~/.config/hearthside/worker.token)
HEARTHSIDE_URL=http://127.0.0.1:8395 python3 examples/worker/memo_worker.py
```

監視プロセスから起動するときは、`examples/house/waker_example.py` の `wake()` から、このスクリプトを実行します (`subprocess.run([sys.executable, ".../memo_worker.py"])`)。
