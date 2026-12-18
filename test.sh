#!/bin/sh
set -e
cd "$(dirname "$0")"
node tests/game.test.js
