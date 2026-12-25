#!/bin/bash
# hearthside を、自分のホームディレクトリの中の 1 つのフォルダーに入れる (Linux、macOS。docs/install.md)。sudo は使わず、OS の共通の場所には書き込まない。
#
#   scripts/install.sh [--prefix DIR] [--config DIR] [--from DIR] [--part server|stt] [--models "ID ..."] [--yes]
#
#   --prefix  インストール先 (既定 ~/.local/share/hearthside)。<prefix>/app に仮想環境、<prefix>/bin にコマンド、<prefix>/models にモデル。
#             利用者のデータ (会話、要約、トークン) も、既定ではここに置く (設定の [server] data)。
#   --config  設定フォルダー (既定 ~/.config/hearthside)。なければ config.toml とキャラクター (profiles/) の見本を置く。あれば変更しない。
#   --from    入れる hearthside のフォルダー (既定: このスクリプトのあるリポジトリ)
#   --part    server (既定: サーバー一式) か stt (音声認識の部品だけ: hearthside-part stt。アプリの PC や別のマシンに置く)
#   --models  取得するモデルの名前 (hearthside models list)。取得の前に、URL・サイズ・保存先・ライセンスを表示して確認する
#   --yes     確認せずに進める (モデルの取得も。内容は表示する)
#
# 待ち受けは 127.0.0.1 だけ (設定の見本と hearthside-part の既定)。削除は scripts/uninstall.sh。
set -eu

PREFIX="$HOME/.local/share/hearthside"
CONFIG="$HOME/.config/hearthside"
FROM="$(cd "$(dirname "$0")/.." && pwd)"
PART=server
MODELS=""
YES=""
while [ $# -gt 0 ]; do
  case "$1" in
    --prefix) PREFIX="$2"; shift 2 ;;
    --config) CONFIG="$2"; shift 2 ;;
    --from) FROM="$2"; shift 2 ;;
    --part) PART="$2"; shift 2 ;;
    --models) MODELS="$2"; shift 2 ;;
    --yes) YES=1; shift ;;
    -h|--help) sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "install.sh: 知らない引数 $1 (--help)" >&2; exit 2 ;;
  esac
done
case "$PART" in server|stt) ;; *) echo "install.sh: --part は server か stt" >&2; exit 2 ;; esac
[ -f "$FROM/pyproject.toml" ] && [ -d "$FROM/server/hearthside" ] || { echo "install.sh: $FROM は hearthside のフォルダーではありません" >&2; exit 1; }

PYTHON="${PYTHON:-python3}"
"$PYTHON" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 14) else 1)' 2>/dev/null || {
  echo "install.sh: Python 3.14 以上が要ります (PYTHON=<python> で指定できます。いま: $("$PYTHON" --version 2>&1 || echo なし))" >&2; exit 1; }
if [ "$PART" = server ] && ! command -v ffmpeg >/dev/null; then
  echo "install.sh: ffmpeg が見つかりません。インストールしてから、もう一度実行してください (サーバーが録音の変換に使います)" >&2; exit 1
fi

APP="$PREFIX/app"
echo "インストール先: $APP (仮想環境)、$PREFIX/bin (コマンド)"
mkdir -p "$PREFIX/bin" "$PREFIX/models"
chmod 700 "$PREFIX"
rm -rf "$APP.new"
"$PYTHON" -m venv "$APP.new"
"$APP.new/bin/pip" install --quiet --disable-pip-version-check -r "$FROM/server/requirements.txt"
"$APP.new/bin/pip" install --quiet --disable-pip-version-check --no-deps "$FROM"
"$APP.new/bin/hearthside" version >/dev/null
rm -rf "$APP.old"
[ -d "$APP" ] && mv "$APP" "$APP.old"
mv "$APP.new" "$APP"
rm -rf "$APP.old"
# the venv was made at app.new: its scripts name that path; they are called through the venv's python instead
for c in hearthside hearthside-part hearthside-errands hearthside-errands-watch hearthside-talk-eval; do
  mod=$(sed -n 's/^'"$c"' = "\(.*\):main"$/\1/p' "$FROM/pyproject.toml")
  [ -n "$mod" ] || continue
  printf '#!/bin/sh\n# hearthside (scripts/install.sh が作成。削除は scripts/uninstall.sh)\nHEARTHSIDE_MODELS="${HEARTHSIDE_MODELS:-%s}" exec "%s" -c "import sys; from %s import main; sys.exit(main())" "$@"\n' \
    "$PREFIX/models" "$APP/bin/python" "$mod" > "$PREFIX/bin/$c"
  chmod 755 "$PREFIX/bin/$c"
done
echo "$("$PREFIX/bin/hearthside" version) をインストールしました"

if [ "$PART" = server ] && [ ! -e "$CONFIG/config.toml" ]; then
  mkdir -p "$CONFIG"
  chmod 700 "$CONFIG"
  [ -d "$CONFIG/profiles" ] || cp -R "$FROM/examples/house/profiles" "$CONFIG/profiles"
  sed -e 's|^profiles = .*|profiles = "profiles"                 # キャラクターのフォルダー (既定はルナ。見本のソラも入っている)|' \
      -e 's|^data = .*|data = "'"$PREFIX"'"   # 会話、要約、依頼、トークンの保存先|' \
      "$FROM/examples/serve/config.toml" > "$CONFIG/config.toml"
  echo "設定の見本を置きました: $CONFIG/config.toml ([llm]、[voice]、[ears]、[companion] を自分の環境に合わせてください)"
fi

if [ -n "$MODELS" ]; then
  # shellcheck disable=SC2086
  "$PREFIX/bin/hearthside" models fetch $MODELS --dir "$PREFIX/models" ${YES:+--yes}
fi

if [ "$PART" = stt ] && [ ! -e "$CONFIG/part-stt.token" ]; then
  mkdir -p "$CONFIG"
  chmod 700 "$CONFIG"
  "$PREFIX/bin/hearthside-part" token "$CONFIG/part-stt.token" >/dev/null
  echo "音声認識の部品のトークンを作りました: $CONFIG/part-stt.token (権限 600。中身は表示しません。サーバーかアプリに同じファイルを渡します)"
fi

echo
echo "コマンド: $PREFIX/bin を PATH に足すと、hearthside と hearthside-part が使えます"
if [ "$PART" = server ]; then
  echo "次に: hearthside check --config $CONFIG/config.toml、hearthside token add pc --private-voices、hearthside serve (127.0.0.1:8395)"
  echo "ダミー部品での動作確認: $APP/bin/python $FROM/scripts/smoke-test.py"
else
  echo "次に: hearthside-part stt --token-file $CONFIG/part-stt.token --command <speech> worker <モデル> --device cpu --threads 4 (127.0.0.1:8401)"
fi
echo "使用量: $(du -sh "$PREFIX" 2>/dev/null | cut -f1) ($PREFIX)"
