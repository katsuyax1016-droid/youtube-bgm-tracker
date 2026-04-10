#!/bin/bash
# 環境変数を .env から読み込んでトラッカーを実行する
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [ -f ".env" ]; then
  export $(grep -v '^#' .env | xargs)
fi

python3 tracker.py
