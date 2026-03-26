#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
echo "==> 构建并启动 docker compose（API + Worker）"
docker compose build
docker compose up -d
docker compose ps
