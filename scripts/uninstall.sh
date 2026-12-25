#!/bin/bash
# scripts/install.sh で入れた hearthside を消す (docs/install.md)。既定では、仮想環境とコマンドと一時ファイルだけを消し、
# 利用者のデータ (会話、要約、トークン) とモデルと設定は残す。最後に、消したものと、残った場所と大きさを表示する。
#
#   scripts/uninstall.sh [--prefix DIR] [--config DIR] [--purge-models] [--purge-all] [--yes]
#
#   --purge-models  モデル (<prefix>/models) も消す
#   --purge-all     全部消す: <prefix> の全部 (利用者のデータも) と、設定フォルダー。消える場所と大きさを表示し、「全部消す」と
#                   入力したときだけ消す (--yes があっても確認する。残したいものは、先にコピーしておく)
#   --yes           --purge-models を確認せずに進める
set -eu

PREFIX="$HOME/.local/share/hearthside"
CONFIG="$HOME/.config/hearthside"
MODELS=""
ALL=""
YES=""
while [ $# -gt 0 ]; do
  case "$1" in
    --prefix) PREFIX="$2"; shift 2 ;;
    --config) CONFIG="$2"; shift 2 ;;
    --purge-models) MODELS=1; shift ;;
    --purge-all) ALL=1; shift ;;
    --yes) YES=1; shift ;;
    -h|--help) sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "uninstall.sh: 知らない引数 $1 (--help)" >&2; exit 2 ;;
  esac
done
PREFIX="${PREFIX%/}"
size() { du -sh "$1" 2>/dev/null | cut -f1; }
case "$PREFIX" in ""|/|"$HOME"|"$HOME/") echo "uninstall.sh: --prefix に $PREFIX は指定できません" >&2; exit 2 ;; esac
[ -d "$PREFIX/app" ] || [ -d "$PREFIX/bin" ] || [ -n "$ALL" ] || { echo "uninstall.sh: $PREFIX には hearthside がありません (app も bin もない)" >&2; exit 1; }

if [ -n "$ALL" ]; then
  echo "消えるもの:"
  [ -d "$PREFIX" ] && echo "  $PREFIX ($(size "$PREFIX")。利用者のデータ、モデル、仮想環境)"
  [ -d "$CONFIG" ] && echo "  $CONFIG ($(size "$CONFIG")。設定、キャラクター、部品のトークン)"
  printf '残したいものがあれば、先にコピーしてください。消すなら「全部消す」と入力してください: '
  read -r answer || answer=""
  [ "$answer" = "全部消す" ] || { echo "消しませんでした"; exit 1; }
  rm -rf "$PREFIX" "$CONFIG"
  echo "消しました: $PREFIX、$CONFIG"
  exit 0
fi

gone=""
for d in "$PREFIX/app" "$PREFIX/app.new" "$PREFIX/app.old" "$PREFIX/bin"; do
  [ -e "$d" ] || continue
  gone="$gone  $d ($(size "$d"))\n"
  rm -rf "$d"
done
find "$PREFIX/models" -name '*.part' -type f -delete 2>/dev/null || true  # fetches cut halfway
rm -rf "$PREFIX/listen" "$PREFIX/tmp" 2>/dev/null || true
if [ -n "$MODELS" ] && [ -d "$PREFIX/models" ]; then
  if [ -z "$YES" ]; then
    printf 'モデル %s (%s) も消しますか？ [y/N] ' "$PREFIX/models" "$(size "$PREFIX/models")"
    read -r answer || answer=""
    case "$answer" in y|Y|yes) ;; *) MODELS="" ;; esac
  fi
  if [ -n "$MODELS" ]; then
    gone="$gone  $PREFIX/models ($(size "$PREFIX/models"))\n"
    rm -rf "$PREFIX/models"
  fi
fi
printf '消したもの:\n%b' "${gone:-  なし\n}"
echo "残したもの:"
left=""
for d in "$PREFIX" "$PREFIX/models" "$CONFIG"; do
  [ -d "$d" ] && { left=1; echo "  $d ($(size "$d"))"; }
done
[ -n "$left" ] || echo "  なし"
echo "全部消すときは: scripts/uninstall.sh --purge-all"
