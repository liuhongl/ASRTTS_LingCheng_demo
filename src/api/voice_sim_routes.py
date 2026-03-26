"""
浏览器「电话模拟」：麦克风录音 → OpenAI 转写 → 已有 Chat 接口推理 → OpenAI TTS 播报。
不经过 SIP/LiveKit，用于调试「一呼一应」话术与 OpenAI 语音链路。
"""

from __future__ import annotations

import logging
from typing import Any

import httpx
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from src.config.settings import get_settings

logger = logging.getLogger("api.voice_sim")

router = APIRouter(prefix="/api/voice-sim", tags=["voice-sim"])

_MAX_UPLOAD_BYTES = 24 * 1024 * 1024


class SpeechRequest(BaseModel):
    """TTS 请求：将助手回复读成音频。"""

    text: str = Field(..., min_length=1, max_length=4096)
    model: str | None = Field(None, description="默认使用 OPENAI_TTS_MODEL")
    voice: str | None = Field(None, description="默认使用 OPENAI_TTS_VOICE")
    speed: float | None = Field(
        None,
        ge=0.25,
        le=4.0,
        description="语速，默认与 OPENAI_TTS_SPEED 一致",
    )


def _openai_base() -> str:
    s = get_settings()
    return (s.openai_base_url or "https://api.openai.com/v1").rstrip("/")


@router.post("/transcribe")
async def transcribe_audio(
    file: UploadFile = File(..., description="浏览器录音，如 webm/wav"),
    language: str = Form("zh"),
    model: str | None = Form(None),
) -> dict[str, str]:
    """
    使用 OpenAI ``/v1/audio/transcriptions`` 将整段音频转为文本。
    与 Worker 内 ``STT_PROVIDER=openai`` 使用同一套密钥与 Base URL。
    """
    s = get_settings()
    if not s.openai_api_key or not s.openai_api_key.strip():
        raise HTTPException(
            status_code=503,
            detail="未配置 OPENAI_API_KEY，无法转写",
        )
    raw = await file.read()
    if len(raw) > _MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="音频过大（上限约 24MB）")
    if not raw:
        raise HTTPException(status_code=400, detail="空文件")

    use_model = (model or s.openai_stt_model or "whisper-1").strip()
    filename = file.filename or "audio.webm"
    url = f"{_openai_base()}/audio/transcriptions"
    headers = {"Authorization": f"Bearer {s.openai_api_key}"}

    # whisper-1 支持 language；其它模型按 OpenAI 文档可选
    data: dict[str, Any] = {
        "model": use_model,
    }
    if language.strip():
        data["language"] = language.strip()

    files = {"file": (filename, raw, file.content_type or "application/octet-stream")}

    async with httpx.AsyncClient(timeout=120.0) as client:
        try:
            resp = await client.post(url, headers=headers, data=data, files=files)
        except httpx.RequestError as exc:
            logger.exception("转写请求失败")
            raise HTTPException(status_code=502, detail=f"无法连接 OpenAI: {exc}") from exc

    if resp.status_code >= 400:
        logger.warning("转写失败 | status=%s | %s", resp.status_code, resp.text[:500])
        raise HTTPException(
            status_code=502,
            detail=f"转写接口错误 ({resp.status_code}): {resp.text[:800]}",
        )

    try:
        out = resp.json()
        text = (out.get("text") or "").strip()
    except Exception as exc:
        raise HTTPException(status_code=502, detail="转写响应解析失败") from exc

    return {"text": text}


@router.post("/speech")
async def text_to_speech(body: SpeechRequest) -> Response:
    """使用 OpenAI ``/v1/audio/speech`` 生成 MP3，供前端播放。"""
    s = get_settings()
    if not s.openai_api_key or not s.openai_api_key.strip():
        raise HTTPException(status_code=503, detail="未配置 OPENAI_API_KEY，无法合成语音")

    spd = body.speed if body.speed is not None else s.openai_tts_speed
    payload = {
        "model": body.model or s.openai_tts_model,
        "voice": body.voice or s.openai_tts_voice,
        "input": body.text.strip(),
        "response_format": "mp3",
        "speed": spd,
    }
    url = f"{_openai_base()}/audio/speech"
    headers = {
        "Authorization": f"Bearer {s.openai_api_key}",
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient(timeout=120.0) as client:
        try:
            resp = await client.post(url, headers=headers, json=payload)
        except httpx.RequestError as exc:
            logger.exception("TTS 请求失败")
            raise HTTPException(status_code=502, detail=f"无法连接 OpenAI: {exc}") from exc

    if resp.status_code >= 400:
        raise HTTPException(
            status_code=502,
            detail=f"TTS 错误 ({resp.status_code}): {resp.text[:800]}",
        )

    return Response(content=resp.content, media_type="audio/mpeg")


@router.get("/config")
async def voice_sim_config() -> dict[str, Any]:
    s = get_settings()
    key = (s.openai_api_key or "").strip()
    suspicious = not key or key in ("oa", "oa-test", "test") or len(key) < 20
    return {
        "default_stt_model": s.openai_stt_model,
        "default_tts_model": s.openai_tts_model,
        "default_tts_voice": s.openai_tts_voice,
        "default_tts_speed": s.openai_tts_speed,
        "openai_configured": bool(key),
        "openai_key_suspicious": suspicious,
    }
