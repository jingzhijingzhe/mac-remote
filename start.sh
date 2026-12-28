#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"

if [ ! -d ".venv" ]; then
  echo "正在创建 Python 虚拟环境..."
  python3 -m venv .venv
fi

source .venv/bin/activate
echo "正在检查并安装依赖..."
pip install -q -r requirements.txt

exec python server.py
