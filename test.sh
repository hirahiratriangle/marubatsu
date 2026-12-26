#!/bin/sh
# アプリのテスト。PR のたびに Actions の「test」が流す。Node と Chrome だけを使う。
# Chrome がない・起動しないときは、飛ばさずに失敗にする。
set -eu
cd "$(dirname "$0")"
node --version
"${CHROME:-${CHROME_BIN:-google-chrome}}" --version
node tests/run.mjs
