#!/bin/bash
# ダミーの LLM・音声認識・音声合成で、サーバーを起動する (お試し)。GPU もモデルも不要。127.0.0.1 だけで待ち受ける。
#   scripts/run-fake.sh [--port N]      N を省くと空きポート。起動すると、URL とダミーのトークンを 1 行で表示する。止めるのは Ctrl-C。
# 使うのは .venv (make setup) か、PYTHON で指定した python。
set -eu
cd "$(dirname "$0")/.."
PYTHON="${PYTHON:-}"
if [ -z "$PYTHON" ]; then
  if [ -x .venv/bin/python ]; then PYTHON=.venv/bin/python; else PYTHON=python3; fi
fi
exec "$PYTHON" server/tests/fake_server.py "$@"
