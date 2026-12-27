# 環境ごとの設定の見本

キャラクターと、アプリ・外部エージェントの設定の見本です。名前とアドレスはすべて架空のものです。`house` は、利用者の環境を指すコード上の名前です。書き方は [docs/house-config.md](../../docs/house-config.md)、サーバー本体の設定の見本は [examples/serve/](../serve/config.toml) と [examples/setups/](../setups/README.md) にあります。

- `profiles/`: キャラクター。`luna/` は既定のルナ、`sora/` は 2 人目の見本のソラ。`RULES.md` と `HOUSE.md` は全員に共通です。声は説明文から作り、声のファイルは入れていません ([docs/voice-recipe.md](../../docs/voice-recipe.md))。`scripts/install.sh` が、設定フォルダーにコピーします。
- `house.json`: Windows アプリの設定。`hearthside.exe` と同じフォルダーに置く (ビルドのときに `--house` で渡して、zip に入れることもできる)。
- `worker-house.json`: 外部エージェント用のコマンド (`hearthside-errands`) と監視プロセス (`hearthside-errands-watch`) に、環境変数 `ERRANDS_HOUSE` で渡す設定。
- `waker_example.py`: 依頼が来たときに監視プロセスが呼ぶ `wake()` の見本。
- `talk-eval/`: 会話の質を測る `hearthside-talk-eval` 用の会話。調整用 (`tune.yaml`)、確認用 (`holdout.yaml`)、長い会話 (`long.json`)。GPU と LLM が必要です。
