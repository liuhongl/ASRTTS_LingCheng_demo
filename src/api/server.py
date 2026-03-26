"""
FastAPI 控制面：发起外呼、查询状态、挂断。

说明：本服务与 LiveKit Agent Worker 进程分离部署；两者共享 ``.env`` 中的 LiveKit 与模型密钥配置。
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.agent.prompts import SCENARIO_LABELS, SCENARIO_TEMPLATES
from src.api.chat_routes import router as chat_router
from src.api.voice_sim_routes import router as voice_sim_router
from src.config.settings import configure_logging, get_settings
from src.telephony.call_manager import CallManager, CallRecord

logger = logging.getLogger("api.server")


def _warn_if_openai_key_suspicious(settings: Any) -> None:
    """环境变量会覆盖 .env；若 shell 里残留 OPENAI_API_KEY=oa，会导致 401 而 .env 里却是真密钥。"""
    k = (settings.openai_api_key or "").strip()
    if not k or k in ("oa", "oa-test", "test") or len(k) < 20:
        logger.warning(
            "OPENAI_API_KEY 过短或疑似占位。若 .env 已配置 sk- 但此处仍异常，"
            "说明进程环境变量覆盖了 .env：请先 unset OPENAI_API_KEY 再启动，或使用 scripts/restart_local.sh"
        )


def _record_to_dict(rec: CallRecord) -> dict[str, Any]:
    return {
        "call_id": rec.call_id,
        "room_name": rec.room_name,
        "phone_e164": rec.phone_e164,
        "scenario": rec.scenario,
        "status": rec.status.value,
        "error_message": rec.error_message,
        "metadata": rec.metadata,
        "created_at": rec.created_at.isoformat(),
        "updated_at": rec.updated_at.isoformat(),
    }


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging(get_settings().log_level)
    settings = get_settings()
    _warn_if_openai_key_suspicious(settings)
    app.state.call_manager = CallManager(settings)
    logger.info("API 已启动 | agent_name=%s", settings.livekit_agent_name)
    logger.info(
        "静态资源 | test-ui=%s chat-ui=%s voice-sim=%s",
        _STATIC_TEST_UI.is_dir(),
        _STATIC_CHAT_UI.is_dir(),
        _STATIC_VOICE_SIM.is_dir(),
    )
    yield
    logger.info("API 关闭")


app = FastAPI(
    title="Outbound Voice Agent API",
    version="1.0.0",
    lifespan=lifespan,
)

_ROOT_STATIC = Path(__file__).resolve().parent.parent.parent / "static"
_STATIC_TEST_UI = _ROOT_STATIC / "test-ui"
_STATIC_CHAT_UI = _ROOT_STATIC / "chat-ui"
_STATIC_VOICE_SIM = _ROOT_STATIC / "voice-sim-ui"

app.include_router(chat_router)
app.include_router(voice_sim_router)


class StartCallRequest(BaseModel):
    """发起外呼请求体。"""

    phone_e164: str = Field(..., description="E.164 号码，例如 +8613800138000")
    scenario: str | None = Field(None, description="场景键，见 prompts.SCENARIO_TEMPLATES")
    extra_prompt: str | None = Field(None, description="附加到系统提示的业务说明")
    attributes: dict[str, Any] | None = Field(None, description="自定义元数据，原样写入 Job metadata")


class StartCallResponse(BaseModel):
    call_id: str
    room_name: str
    status: str


def _get_manager(app: FastAPI) -> CallManager:
    return app.state.call_manager


@app.get("/")
async def root() -> RedirectResponse:
    """默认进入外呼测试台；多轮文本对话见 /chat-ui/。"""
    if _STATIC_TEST_UI.is_dir():
        return RedirectResponse(url="/test-ui/")
    if _STATIC_CHAT_UI.is_dir():
        return RedirectResponse(url="/chat-ui/")
    if _STATIC_VOICE_SIM.is_dir():
        return RedirectResponse(url="/voice-sim-ui/")
    return RedirectResponse(url="/docs")


@app.get("/api/scenarios")
async def list_scenarios() -> list[dict[str, str]]:
    """供测试台加载下拉选项：场景键、标题与完整说明。"""
    items: list[dict[str, str]] = []
    for key, description in SCENARIO_TEMPLATES.items():
        items.append(
            {
                "key": key,
                "title": SCENARIO_LABELS.get(key, key),
                "description": description.strip(),
            }
        )
    items.sort(key=lambda row: (0 if row["key"] == "default" else 1, row["key"]))
    return items


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/call", response_model=StartCallResponse)
async def start_call(body: StartCallRequest) -> StartCallResponse:
    """
    触发一次外呼：创建房间、调度 Agent、经 SIP Trunk 拨号。
    """
    mgr = _get_manager(app)
    try:
        rec = await mgr.start_outbound_call(
            phone_e164=body.phone_e164.strip(),
            scenario=body.scenario,
            extra_prompt=body.extra_prompt,
            attributes=body.attributes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("外呼接口失败")
        raise HTTPException(status_code=502, detail=f"LiveKit/SIP 调用失败: {exc}") from exc

    return StartCallResponse(call_id=rec.call_id, room_name=rec.room_name, status=rec.status.value)


@app.get("/api/call/{call_id}/status")
async def call_status(call_id: str) -> dict[str, Any]:
    mgr = _get_manager(app)
    try:
        rec = await mgr.get_status(call_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="call_id 不存在") from exc
    return _record_to_dict(rec)


@app.post("/api/call/{call_id}/hangup")
async def hangup_call(call_id: str) -> dict[str, Any]:
    mgr = _get_manager(app)
    try:
        rec = await mgr.hangup(call_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="call_id 不存在") from exc
    except Exception as exc:
        logger.exception("挂断失败")
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return _record_to_dict(rec)


@app.get("/api/calls")
async def list_calls() -> list[dict[str, Any]]:
    mgr = _get_manager(app)
    records = await mgr.list_calls()
    return [_record_to_dict(r) for r in records]


# 挂载放在所有 API 路由之后，避免与动态路由冲突；更新代码后需重启 uvicorn 才会生效。
if _STATIC_TEST_UI.is_dir():
    app.mount(
        "/test-ui",
        StaticFiles(directory=str(_STATIC_TEST_UI), html=True),
        name="test-ui",
    )
if _STATIC_CHAT_UI.is_dir():
    app.mount(
        "/chat-ui",
        StaticFiles(directory=str(_STATIC_CHAT_UI), html=True),
        name="chat-ui",
    )
if _STATIC_VOICE_SIM.is_dir():
    app.mount(
        "/voice-sim-ui",
        StaticFiles(directory=str(_STATIC_VOICE_SIM), html=True),
        name="voice-sim-ui",
    )
