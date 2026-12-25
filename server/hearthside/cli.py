"""hearthside のコマンド (python -m hearthside.cli でも同じ)。

  hearthside serve --config F                        サーバーを動かす (F: 設定ファイル。docs/serve.md)
  hearthside check --config F                        設定ファイルとキャラクターを読めるか確かめる (サーバーは動かさない)
  hearthside token add 名前 [--role R] [--private-voices] [--answers] --config F
                                                     トークンを作る。表示はこの 1 回だけ (ファイルにはハッシュだけを保存する)。
                                                     --private-voices: 会話の返事の音声と、保存した声を使える
                                                     --answers: 依頼の確認に、その端末で答えられる (client だけ)
  hearthside token answers 名前 on|off --config F    --answers の権限を後から付ける・外す。トークンは変わらない
  hearthside token import 名前 [--role R] [--private-voices] [--answers] --config F < ハッシュ
                                                     ほかのサーバーで作ったトークンを、SHA-256 (16 進 64 桁、標準入力) で登録する
  hearthside token list --config F                   トークンの名前、役割、権限 (トークンは表示しない)
  hearthside token remove 名前 --config F            トークンを消す (次のリクエストから使えない)
  hearthside login add 名前 --config F                オーナーのログイン名を登録する (前段のリバースプロキシがヘッダーで伝える名前。
                                                     tailscale serve なら Tailscale-User-Login。docs/serve.md「管理画面」)
  hearthside login remove 名前 --config F            オーナーのログイン名を消す
  hearthside login list --config F                   オーナーのログイン名の一覧
  hearthside models list|fetch|remove ...           モデルと実行ファイルを、内容を表示し、確認してから取得する (docs/models.md)
  hearthside version

R: owner (管理画面)、client (Windows アプリなどの端末。既定)、page (自作の Web 画面)、worker (依頼を実行する外部エージェント)。
--config を書かないと、HEARTHSIDE_CONFIG か ~/.config/hearthside/config.toml を読む。"""
import argparse
import logging
import os
import sys

from . import __version__

DEFAULT_CONFIG = "~/.config/hearthside/config.toml"


def _config(path):
    from .config_file import Config, ConfigError
    try:
        return Config(path or os.environ.get("HEARTHSIDE_CONFIG") or DEFAULT_CONFIG)
    except ConfigError as e:
        sys.exit(f"hearthside: {e}")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["models"]:  # needs no config (hearthside.models)
        from .models import main as models
        return models(argv[1:])
    from .tokens import ROLES, TokenFile
    p = argparse.ArgumentParser(prog="hearthside", description="hearthside: OpenAI 互換の LLM に日本語の音声入力と音声出力を付けるサーバー")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("serve", "check"):
        sub.add_parser(name).add_argument("--config")
    t = sub.add_parser("token").add_subparsers(dest="what", required=True)
    a = t.add_parser("add")
    a.add_argument("name")
    a.add_argument("--role", choices=sorted(ROLES), default="client")
    a.add_argument("--private-voices", action="store_true", help="会話の返事の音声と、保存した声を使える (client の端末に付ける。owner はいつも使える)")
    a.add_argument("--answers", action="store_true", help="依頼の確認に、その端末で答えられる (client だけ。オーナーの端末に付ける)")
    a.add_argument("--config")
    i = t.add_parser("import")
    i.add_argument("name")
    i.add_argument("--role", choices=sorted(ROLES), default="client")
    i.add_argument("--private-voices", action="store_true")
    i.add_argument("--answers", action="store_true")
    i.add_argument("--config")
    m = t.add_parser("answers")
    m.add_argument("name")
    m.add_argument("on", choices=["on", "off"])
    m.add_argument("--config")
    t.add_parser("list").add_argument("--config")
    r = t.add_parser("remove")
    r.add_argument("name")
    r.add_argument("--config")
    lg = sub.add_parser("login").add_subparsers(dest="what", required=True)
    for what in ("add", "remove"):
        x = lg.add_parser(what)
        x.add_argument("name")
        x.add_argument("--config")
    lg.add_parser("list").add_argument("--config")
    sub.add_parser("version")
    args = p.parse_args(argv)

    if args.cmd == "version":
        print(__version__)
        return 0
    cfg = _config(args.config)
    if args.cmd == "login":
        from .logins import LoginFile
        f = LoginFile(cfg.logins)
        try:
            if args.what == "list":
                for e in f.list():
                    print(f"{e['login']}\t{e.get('added') or ''}")
            elif args.what == "add":
                print(f"{args.name}: {'登録しました (次のリクエストから有効)' if f.add(args.name) else 'もうあります'}", file=sys.stderr)
            elif not f.remove(args.name):
                sys.exit(f"hearthside: {args.name} はありません")
        except ValueError as e:
            sys.exit(f"hearthside: {e}")
        return 0
    if args.cmd == "token":
        f = TokenFile(cfg.tokens)
        if args.what == "add":
            try:
                token = f.add(args.name, args.role, args.private_voices, answers=args.answers)
            except ValueError as e:
                sys.exit(f"hearthside: {e}")
            print(f"{args.name} ({args.role}) のトークン。表示はこの 1 回だけです。クライアントに設定してください:", file=sys.stderr)
            print(token)
        elif args.what == "import":
            try:
                f.add_hash(args.name, args.role, sys.stdin.readline(), args.private_voices, answers=args.answers)
            except ValueError as e:
                sys.exit(f"hearthside: {e}")
            print(f"{args.name} ({args.role}) を登録しました (トークンはそのまま使えます)", file=sys.stderr)
        elif args.what == "list":
            for e in f.list():
                print(f"{e['name']}\t{e['role']}\t{'private-voices' if e['private_voices'] else '-'}\t{'answers' if e['answers'] else '-'}\t{e['made'] or ''}")
        elif args.what == "answers":
            try:
                found = f.mark(args.name, args.on == "on")
            except ValueError as e:
                sys.exit(f"hearthside: {e}")
            if not found:
                sys.exit(f"hearthside: {args.name} のトークンはありません")
            print(f"{args.name}: --answers の権限を{'付けました' if args.on == 'on' else '外しました'} (次のリクエストから有効)", file=sys.stderr)
        elif not f.remove(args.name):
            sys.exit(f"hearthside: {args.name} のトークンはありません")
        return 0

    from .config_file import ConfigError
    from .serve import Server
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        server = Server(cfg)
    except (ConfigError, OSError, ValueError) as e:
        sys.exit(f"hearthside: {e}")
    if args.cmd == "check":
        print(f"ok: {cfg.host}:{cfg.port}, data {cfg.data}, character {server.companion.character['name']}")
        return 0
    server.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
