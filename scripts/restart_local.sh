#!/usr/bin/env bash
# 本地重启 API + Worker。确保使用项目根目录 .env，而不是 shell 里残留的 OPENAI_API_KEY=oa 等占位。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
export PYTHONPATH=.

# pydantic-settings：环境变量优先于 .env。若曾在终端 export 过测试占位，会覆盖 .env 里的真实 sk- 密钥。
unset OPENAI_API_KEY DEEPGRAM_API_KEY DASHSCOPE_API_KEY 2>/dev/null || true

LOG_API="${LOG_API:-/tmp/asrtts-uvicorn.log}"
LOG_WK="${LOG_WK:-/tmp/asrtts-worker.log}"

echo "==> 停止旧进程…"
P=$(lsof -ti :8080 -sTCP:LISTEN 2>/dev/null || true)
if [ -n "${P:-}" ]; then kill $P && echo "   已结束 8080: $P"; fi
pkill -f "src/agent/voice_agent.py" 2>/dev/null && echo "   已结束 voice_agent" || true
sleep 1

echo "==> 启动 API（日志 ${LOG_API}）…"
nohup .venv/bin/uvicorn src.api.server:app --host 127.0.0.1 --port 8080 >>"$LOG_API" 2>&1 &
echo "   API PID=$!"
sleep 2

echo "==> 启动 Worker（日志 ${LOG_WK}）…"
nohup .venv/bin/python src/agent/voice_agent.py dev >>"$LOG_WK" 2>&1 &
echo "   Worker PID=$!"
sleep 2

curl -s http://127.0.0.1:8080/health && echo "" || echo "API 未响应，请查 ${LOG_API}"
echo "完成。"
