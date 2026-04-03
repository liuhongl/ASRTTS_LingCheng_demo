"""
文本多轮对话 Playground：走 Chat Completions 兼容接口，便于调试系统提示词与话术。
LLM 提供方由 LLM_PROVIDER 控制：qianwen（千问 DashScope，默认）或 openai。
"""

from __future__ import annotations

import logging
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from src.agent.prompts import SCENARIO_TEMPLATES, build_system_prompt
from src.config.settings import get_settings

logger = logging.getLogger("api.chat")

router = APIRouter(prefix="/api/chat", tags=["chat-playground"])


class ChatTurnMessage(BaseModel):
    """单条对话（仅用户与助手，不含 system）。"""

    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1)


class ChatTurnRequest(BaseModel):
    """
    一轮请求：客户端携带当前完整历史（须以 user 结尾，即本轮用户输入在列表末尾）。
    """

    system_prompt: str | None = Field(
        None,
        description="系统提示词；为空则使用服务端默认外呼助手提示（与语音 Agent 基础规则一致）",
    )
    messages: list[ChatTurnMessage] = Field(..., min_length=1)
    model: str | None = Field(None, description="覆盖默认 LLM 模型")

    @field_validator("messages")
    @classmethod
    def last_must_be_user(cls, v: list[ChatTurnMessage]) -> list[ChatTurnMessage]:
        if not v or v[-1].role != "user":
            raise ValueError("messages 最后一条必须是 user，表示本轮用户输入")
        return v


class ChatTurnResponse(BaseModel):
    role: Literal["assistant"] = "assistant"
    content: str


async def _openai_chat_completion(
    *,
    api_key: str,
    base_url: str,
    model: str,
    openai_messages: list[dict[str, str]],
) -> str:
    url = base_url.rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    body: dict = {
        "model": model,
        "messages": openai_messages,
        "temperature": 0.7,
    }
    async with httpx.AsyncClient(timeout=120.0) as client:
        try:
            resp = await client.post(url, headers=headers, json=body)
        except httpx.RequestError as exc:
            logger.exception("OpenAI 请求失败")
            raise HTTPException(status_code=502, detail=f"无法连接模型服务: {exc}") from exc

    if resp.status_code >= 400:
        detail = resp.text[:2000] if resp.text else resp.reason_phrase
        logger.warning("OpenAI 返回错误 | status=%s | body=%s", resp.status_code, detail)
        raise HTTPException(
            status_code=502,
            detail=f"模型接口错误 ({resp.status_code}): {detail}",
        )

    try:
        data = resp.json()
        choice = data["choices"][0]
        msg = choice["message"]
        content = msg.get("content") or ""
        if not isinstance(content, str):
            content = str(content)
        return content
    except (KeyError, IndexError, TypeError) as exc:
        logger.exception("解析 OpenAI 响应失败 | body=%s", resp.text[:500])
        raise HTTPException(status_code=502, detail="模型响应格式异常") from exc


def _llm_credentials() -> tuple[str, str, str]:
    """返回 (base_url, api_key, model) 根据当前 LLM_PROVIDER。"""
    s = get_settings()
    if s.llm_provider == "qianwen":
        return s.dashscope_base_url, s.dashscope_api_key or "", s.dashscope_llm_model
    return (
        (s.openai_base_url or "https://api.openai.com/v1").rstrip("/"),
        s.openai_api_key or "",
        s.openai_llm_model,
    )


@router.get("/config")
async def chat_config() -> dict[str, str | bool]:
    s = get_settings()
    _, _, default_model = _llm_credentials()
    return {
        "llm_provider": s.llm_provider,
        "default_model": default_model,
        "openai_configured": bool(s.openai_api_key and s.openai_api_key.strip()),
        "dashscope_configured": bool(s.dashscope_api_key and s.dashscope_api_key.strip()),
    }


@router.get("/system-preset/{scenario_key}")
async def system_preset(scenario_key: str) -> dict[str, str]:
    """将语音侧场景模板转为完整系统提示，供 Playground 一键填入。"""
    key = scenario_key.strip()
    if key == "custom" or not key:
        return {"system_prompt": ""}
    if key not in SCENARIO_TEMPLATES:
        raise HTTPException(status_code=404, detail="未知场景键")
    text = build_system_prompt(key, None)
    return {"system_prompt": text}


@router.post("/turn", response_model=ChatTurnResponse)
async def chat_turn(body: ChatTurnRequest) -> ChatTurnResponse:
    s = get_settings()
    base_url, api_key, default_model = _llm_credentials()

    if not api_key.strip():
        key_name = "DASHSCOPE_API_KEY" if s.llm_provider == "qianwen" else "OPENAI_API_KEY"
        raise HTTPException(
            status_code=503,
            detail=f"未配置 {key_name}，无法使用文本对话 Playground",
        )

    model = (body.model or default_model).strip()
    system_text = body.system_prompt
    if system_text is None or not system_text.strip():
        system_text = build_system_prompt("default", None)

    openai_messages: list[dict[str, str]] = [{"role": "system", "content": system_text.strip()}]
    for m in body.messages:
        openai_messages.append({"role": m.role, "content": m.content.strip()})

    try:
        content = await _openai_chat_completion(
            api_key=api_key,
            base_url=base_url,
            model=model,
            openai_messages=openai_messages,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("对话推理异常")
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return ChatTurnResponse(content=content)
