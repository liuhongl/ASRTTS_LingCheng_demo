# ASRTTS_LingCheng

基于 **LiveKit Agents + SIP 外呼** 的多轮中文语音对话系统：控制面为 **FastAPI**，媒体与电话由 **LiveKit** 承载；Worker 内为 **STT → LLM → TTS**（默认 **Deepgram STT + OpenAI LLM/TTS**），并集成 **Silero VAD** 与多语言 **Turn Detection**（支持打断与误打断恢复）。

---

## 快速开始：如何启动

### 1. 准备环境

- **Python 3.12+**（与 `Dockerfile` 一致）
- 克隆仓库后进入项目根目录：

```bash
cd /path/to/ASRTTS_LINGCHENG
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

### 2. 配置 `.env`

用编辑器打开 `.env`，至少配置：

| 用途 | 说明 |
|------|------|
| **仅调试网页（文本对话 / 对话模拟）** | 配置 **`OPENAI_API_KEY`**；`LIVEKIT_*` 可先填占位非空值，否则部分校验可能失败。 |
| **真外呼 + 语音 Worker** | 填写真实的 **`LIVEKIT_URL`、`LIVEKIT_API_KEY`、`LIVEKIT_API_SECRET`**、**`SIP_OUTBOUND_TRUNK_ID`**，以及 **`DEEPGRAM_API_KEY`**（`STT_PROVIDER=deepgram` 时）与 **`OPENAI_API_KEY`**。 |

详细变量说明见仓库内 **`.env.example`** 注释。

> **注意**：若在终端里 `export` 过占位的 `OPENAI_API_KEY`，会覆盖 `.env`。启动前可执行 `unset OPENAI_API_KEY`，或使用项目提供的 **`bash scripts/restart_local.sh`**（会先 `unset` 再后台启动 API 与 Worker）。

### 3. 启动 API 服务（必选）

在项目根目录执行（需 **`PYTHONPATH`** 指向当前目录）：

```bash
export PYTHONPATH=.
.venv/bin/uvicorn src.api.server:app --host 127.0.0.1 --port 8080
```

或使用系统 Python：

```bash
export PYTHONPATH=.
uvicorn src.api.server:app --host 0.0.0.0 --port 8080
```

**健康检查**（另开终端）：

```bash
curl http://127.0.0.1:8080/health
# 期望返回: {"status":"ok"}
```

### 4. 用浏览器打开调试界面

API 启动后，在浏览器访问：

| 地址 | 说明 |
|------|------|
| <http://127.0.0.1:8080/> | 默认跳转到 **外呼测试台**（`/test-ui/`） |
| <http://127.0.0.1:8080/test-ui/> | **外呼测试台**：发起 SIP 外呼、查状态、挂断 |
| <http://127.0.0.1:8080/chat-ui/> | **文本对话**：多轮对话调试系统提示词 |
| <http://127.0.0.1:8080/voice-sim-ui/> | **对话模拟**：麦克风录音 / 键盘输入 → 转写 → 对话 → TTS（**不经过 LiveKit 电话**） |
| <http://127.0.0.1:8080/docs> | **OpenAPI（Swagger）** 文档 |

### 5. （可选）启动语音 Worker —— 仅真外呼需要

**仅使用 `/chat-ui/`、`/voice-sim-ui/` 调试 OpenAI 链路时，不必启动本进程。**

需要 **真实电话外呼** 或 **LiveKit 房间内实时语音 Agent** 时再开：

```bash
export PYTHONPATH=.
.venv/bin/python src/agent/voice_agent.py dev
```

确保 `.env` 中 **`LIVEKIT_AGENT_NAME`** 与 Worker 里 `@rtc_session(agent_name=...)` 一致。

---

## 界面说明：ASRTTS 调试工具（对话模拟）

下图 **「对话模拟」** 页面（`/voice-sim-ui/`）用于在浏览器里调试：**自动听音 / 手动录音 / 键盘输入** → OpenAI 转写 → 多轮对话 → TTS 播报，便于调系统提示词与音色，无需先打通 SIP。

![ASRTTS 调试工具 - 对话模拟界面](docs/images/voice-sim-ui.png)

**使用要点摘要：**

- 顶部可在 **外呼测试台 / 文本对话 / 对话模拟** 之间切换（同一 API 下的不同静态页）。
- **场景预设**、**系统提示词**、**语音转写语言**（如 `zh`）可在页面上编辑。
- **自动通话**模式：开始后会检测说话与停顿，停顿约 **1 秒** 后提交转写并走模型与播音；具体逻辑见 `static/voice-sim-ui/` 前端代码。
- **建议佩戴耳机** 外放，减轻回声导致的误触发。
- 环境嘈杂时，可在浏览器开发者工具控制台调节阈值（若页面说明中有 `window.__VOICE_THRESH` 等变量，以当前前端版本为准）。

---

## 架构概要

1. 客户端调用 `POST /api/call`，服务生成 `call_id` / `room_name`。
2. 调用 LiveKit **Agent Dispatch** 将 Worker 派入房间，再经 **Outbound SIP Trunk** 对用户号码外呼。
3. 用户接听后，Worker 内 `AgentSession` 完成实时 ASR → LLM → TTS，音频在房间内往返。
4. `POST /api/call/{call_id}/hangup` 通过删除房间等方式结束会话。

详细设计与选型说明见 `src/` 各模块注释及 `.env.example`。

---

## Docker

```bash
cp .env.example .env && vim .env
docker compose up --build -d
```

`docker-compose.yml` 中 `api` 与 `worker` 共用镜像，通过启动命令区分角色。**LiveKit Server** 请使用 Cloud 或按 [LiveKit 文档](https://docs.livekit.io/) 单独部署，本仓库未内置。

---

## API 摘要

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/health` | 存活探测 |
| POST | `/api/call` | 发起外呼（`phone_e164`、`scenario`、`extra_prompt` 等） |
| GET | `/api/call/{call_id}/status` | 查询呼叫状态 |
| POST | `/api/call/{call_id}/hangup` | 挂断 |
| GET | `/api/calls` | 列出当前进程内的呼叫记录 |

更多接口见 **`/docs`**（含 Chat、Voice Sim 等）。

---

## 测试外呼

配置好 `.env` 后：

```bash
export PYTHONPATH=.
python scripts/make_call.py +8613800138000 notification
```

或直接对 `POST /api/call` 发送 JSON。

---

## 单元测试

```bash
export PYTHONPATH=.
pytest tests/
```

`tests/conftest.py` 会注入最小环境变量，避免导入 `Settings` 失败。

---

## SIP / Trunk

应用在 LiveKit 侧使用 **`SIP_OUTBOUND_TRUNK_ID`**（一般为 `ST_` 前缀）。可参考：

- [LiveKit：Outbound calls](https://docs.livekit.io/sip/outbound-calls/)
- 仓库内 `src/telephony/sip_config.py` 中的说明

---

## 常见问题

- **Worker 不进房 / 无外呼音**：检查 Agent 是否已注册、`LIVEKIT_AGENT_NAME` 是否与 Dispatch 一致、LiveKit 密钥是否正确。
- **SIP 失败**：核对 Trunk ID、号码格式（E.164）、运营商与 LiveKit 侧出站规则。
- **直连模式报密钥错误**：确认 `VOICE_PIPELINE_MODE=direct` 且已填 `DEEPGRAM_API_KEY` 与 `OPENAI_API_KEY`；或改为 `livekit_inference` 并配置 Inference 相关变量（见 `.env.example`）。
- **`/chat-ui/` 或接口报 503（未配置 OPENAI）**：在 `.env` 中填写 **`OPENAI_API_KEY`**，并避免 shell 环境变量覆盖。
- **静态页 404**：确认从项目根启动 `uvicorn`，且 `static/` 下对应目录存在；更新代码后需重启 `uvicorn`。

---

## 技术调研报告（可打印 PDF，非本 README）

与**安装/启动说明**无关的独立调研文档：**[`docs/research-survey-report.html`](docs/research-survey-report.html)**（ASR/TTS、LLM/对话管理、TEN / LiveKit / Pipecat 等对照）。用浏览器打开 → **打印 → 另存为 PDF**。

---

## 许可证与致谢

项目使用的第三方服务与 SDK 请遵循其各自许可与使用条款（LiveKit、OpenAI、Deepgram 等）。
