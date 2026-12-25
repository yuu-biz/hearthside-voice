#!/bin/bash
# 公開用のブランチを、手元のリポジトリに作る (docs/testing.md)。指定した版のファイルを、履歴を含まない 1 つのコミットにして、BRANCH に置く。
# push はしない。作る前に、公開前の検査をファイルと履歴 (--history) の両方で行い、1 件でも見つかれば作らずに止まる。
#
#   scripts/public-branch.sh [--ref REF] [--branch BRANCH] [--name NAME] [--email EMAIL]
#
#   --ref     公開する版 (既定 origin/main。タグでもよい)
#   --branch  作るブランチの名前 (既定 public/<版>。すでにあれば止まる)
#   --name、--email  そのコミットの作者 (既定 hearthside、hearthside@example.com)
set -eu
cd "$(dirname "$0")/.."
REF=origin/main
BRANCH=""
NAME=hearthside
EMAIL=hearthside@example.com
while [ $# -gt 0 ]; do
  case "$1" in
    --ref) REF="$2"; shift 2 ;;
    --branch) BRANCH="$2"; shift 2 ;;
    --name) NAME="$2"; shift 2 ;;
    --email) EMAIL="$2"; shift 2 ;;
    -h|--help) sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "public-branch.sh: 知らない引数 $1 (--help)" >&2; exit 2 ;;
  esac
done
git rev-parse --verify -q "$REF^{commit}" >/dev/null || { echo "public-branch.sh: $REF がありません" >&2; exit 1; }
VERSION=$(git show "$REF:server/hearthside/__init__.py" | sed -n 's/^__version__ = "\(.*\)"$/\1/p')
BRANCH="${BRANCH:-public/$VERSION}"
git rev-parse --verify -q "refs/heads/$BRANCH" >/dev/null && { echo "public-branch.sh: ブランチ $BRANCH はすでにあります" >&2; exit 1; }

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
git archive "$REF" | tar -x -C "$WORK"
(
  cd "$WORK"
  git init -q -b main
  git add -A
  export GIT_AUTHOR_NAME="$NAME" GIT_AUTHOR_EMAIL="$EMAIL" GIT_COMMITTER_NAME="$NAME" GIT_COMMITTER_EMAIL="$EMAIL"
  export GIT_AUTHOR_DATE="$(git -C "$OLDPWD" log -1 --format=%aI "$REF")" GIT_COMMITTER_DATE="$(git -C "$OLDPWD" log -1 --format=%aI "$REF")"
  git commit -q -m "hearthside $VERSION"
  scripts/public-check.sh --history
) || { echo "public-branch.sh: 公開前の検査で見つかったので、ブランチは作りません" >&2; exit 1; }
git fetch -q "$WORK" "main:refs/heads/$BRANCH"
echo "ブランチ $BRANCH を作りました ($(git rev-parse --short "$BRANCH")、1 コミット、作者 $NAME)。push はしていません。"
