# hearthside の試験と、ダミー部品での起動 (README の「開発する」)。GPU もモデルも不要。
# 負荷を抑えるとき: make NICE="nice -n 19" test
VENV ?= .venv
PY := $(VENV)/bin/python
NICE ?=

.PHONY: setup test test-python test-node test-screen test-contract test-through test-install test-docker public-check fake-server

setup:  ## 仮想環境と依存パッケージを、このフォルダーの中に入れる。ffmpeg は先にインストールしておく
	@command -v ffmpeg >/dev/null || { echo 'ffmpeg が見つかりません。インストールしてから、もう一度実行してください (サーバーが録音の変換に使います)'; exit 1; }
	python3 -m venv $(VENV)
	$(VENV)/bin/pip install --quiet -r server/requirements.txt -r server/requirements-voice.txt
	$(VENV)/bin/pip install --quiet --no-deps -e .
	cd clients/desktop && npm ci --ignore-scripts

test: test-python test-node test-through public-check  ## 単体、API の仕様、結合、公開前の検査

test-python:  ## サーバーの単体試験と、API の仕様との照合
	cd server && $(NICE) ../$(PY) -m unittest discover -s tests
	cd server && $(NICE) ../$(PY) -m unittest discover -s tests/layers -p 'test_contract.py'
	cd server && $(NICE) ../$(PY) -m unittest discover -s tests/layers -p 'test_docker.py'

test-docker:  ## Docker のお試し構成をビルドし、会話を 1 往復する (test には含まれない)
	cd server && HEARTHSIDE_TEST_DOCKER=1 $(NICE) ../$(PY) -m unittest discover -s tests/layers -p 'test_docker.py' -v

test-node:  ## Windows アプリの中核部分の単体試験と、API の仕様との照合
	cd clients/desktop && $(NICE) npm test

test-screen:  ## Electron を仮想画面 (xvfb) で動かす画面の試験 (test には含まれない)。先に node node_modules/electron/install.js を実行するか、ELECTRON=<実行ファイル> で渡す
	cd clients/desktop && $(NICE) xvfb-run -a npm run test:screen

test-contract:  ## API の仕様との照合だけ
	cd server && $(NICE) ../$(PY) -m unittest discover -s tests/layers -p 'test_contract.py'
	cd clients/desktop && $(NICE) node --test test/contract.test.mjs

test-through:  ## 結合試験: ダミー部品のサーバーとアプリの中核部分を HTTP でつなぐ
	cd server && $(NICE) ../$(PY) -m unittest discover -s tests/layers -p 'test_through.py'

test-install:  ## scripts/install.sh と uninstall.sh の試験 (test には含まれない。パッケージを取得する)
	cd server && HEARTHSIDE_TEST_INSTALL=1 PYTHON=python3 $(NICE) ../$(PY) -m unittest discover -s tests/layers -p 'test_install.py'

public-check:  ## 公開前の検査
	scripts/public-check.sh

fake-server:  ## ダミー部品でサーバーを起動する (127.0.0.1 だけ)。止めるのは Ctrl-C
	scripts/run-fake.sh
