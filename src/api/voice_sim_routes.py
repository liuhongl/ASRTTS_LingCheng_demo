"""
浏览器「电话模拟」：麦克风录音 → OpenAI 转写 → 已有 Chat 接口推理 → TTS 播报。
TTS 提供方由 TTS_PROVIDER 控制：qianwen（千问 DashScope CosyVoice SDK，默认）或 openai。
不经过 SIP/LiveKit，用于调试「一呼一应」话术与语音链路。
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

import httpx
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from src.config.settings import get_settings


def _patch_ssl() -> None:
    """macOS 系统 Python 默认证书库可能缺失，修补为 certifi 提供的证书。"""
    if os.environ.get("SSL_CERT_FILE"):
        return
    try:
        import certifi
        os.environ["SSL_CERT_FILE"] = certifi.where()
    except ImportError:
        pass


_patch_ssl()

logger = logging.getLogger("api.voice_sim")

router = APIRouter(prefix="/api/voice-sim", tags=["voice-sim"])

_MAX_UPLOAD_BYTES = 24 * 1024 * 1024


class SpeechRequest(BaseModel):
    """TTS 请求：将助手回复读成音频。"""

    text: str = Field(..., min_length=1, max_length=4096)
    model: str | None = Field(None, description="默认使用配置的 TTS 模型")
    voice: str | None = Field(None, description="默认使用配置的 TTS 音色")
    speed: float | None = Field(
        None,
        ge=0.25,
        le=4.0,
        description="语速，默认与配置的 TTS 语速一致",
    )


def _openai_base() -> str:
    s = get_settings()
    return (s.openai_base_url or "https://api.openai.com/v1").rstrip("/")


def _tts_credentials() -> tuple[str, str, str, str, float]:
    """返回 (base_url, api_key, model, voice, speed) 根据当前 TTS_PROVIDER（仅 openai 使用）。"""
    s = get_settings()
    return (
        _openai_base(),
        s.openai_api_key or "",
        s.openai_tts_model,
        s.openai_tts_voice,
        s.openai_tts_speed,
    )


async def _dashscope_tts(text: str, api_key: str, ws_url: str, model: str, voice: str) -> bytes:
    """使用 DashScope SDK（CosyVoice）合成语音，在线程池中运行阻塞调用。"""
    import dashscope
    from dashscope.audio.tts_v2 import SpeechSynthesizer

    def _sync() -> bytes:
        dashscope.api_key = api_key
        dashscope.base_websocket_api_url = ws_url
        s = SpeechSynthesizer(model=model, voice=voice)
        return s.call(text) or b""

    return await asyncio.to_thread(_sync)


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
    """调用 TTS 接口生成 MP3，供前端播放。TTS 提供方由 TTS_PROVIDER 控制。"""
    s = get_settings()

    # ── 千问 DashScope CosyVoice（SDK，WebSocket 调用）──────────────────────
    if s.tts_provider == "qianwen":
        api_key = (s.dashscope_api_key or "").strip()
        if not api_key:
            raise HTTPException(status_code=503, detail="未配置 DASHSCOPE_API_KEY，无法合成语音")
        model = body.model or s.dashscope_tts_model
        voice = body.voice or s.dashscope_tts_voice
        try:
            audio = await _dashscope_tts(
                text=body.text.strip(),
                api_key=api_key,
                ws_url=s.dashscope_tts_ws_url,
                model=model,
                voice=voice,
            )
        except Exception as exc:
            logger.exception("千问 TTS 合成失败")
            raise HTTPException(status_code=502, detail=f"千问 TTS 错误: {exc}") from exc
        if not audio:
            raise HTTPException(status_code=502, detail="千问 TTS 返回空音频，请检查音色或模型名称")
        return Response(content=audio, media_type="audio/mpeg")

    # ── OpenAI TTS（REST HTTP 调用）─────────────────────────────────────────
    _, api_key, default_model, default_voice, default_speed = _tts_credentials()
    if not api_key.strip():
        raise HTTPException(status_code=503, detail="未配置 OPENAI_API_KEY，无法合成语音")

    spd = body.speed if body.speed is not None else default_speed
    payload = {
        "model": body.model or default_model,
        "voice": body.voice or default_voice,
        "input": body.text.strip(),
        "response_format": "mp3",
        "speed": spd,
    }
    url = f"{_openai_base()}/audio/speech"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

    async with httpx.AsyncClient(timeout=120.0) as client:
        try:
            resp = await client.post(url, headers=headers, json=payload)
        except httpx.RequestError as exc:
            logger.exception("TTS 请求失败")
            raise HTTPException(status_code=502, detail=f"无法连接 OpenAI: {exc}") from exc

    if resp.status_code >= 400:
        raise HTTPException(status_code=502, detail=f"TTS 错误 ({resp.status_code}): {resp.text[:800]}")

    return Response(content=resp.content, media_type="audio/mpeg")


@router.get("/config")
async def voice_sim_config() -> dict[str, Any]:
    s = get_settings()
    openai_key = (s.openai_api_key or "").strip()
    openai_suspicious = not openai_key or openai_key in ("oa", "oa-test", "test") or len(openai_key) < 20

    if s.tts_provider == "qianwen":
        default_model, default_voice, default_speed = s.dashscope_tts_model, s.dashscope_tts_voice, s.dashscope_tts_speed
    else:
        _, _, default_model, default_voice, default_speed = _tts_credentials()

    return {
        "tts_provider": s.tts_provider,
        "default_stt_model": s.openai_stt_model,
        "default_tts_model": default_model,
        "default_tts_voice": default_voice,
        "default_tts_speed": default_speed,
        "openai_configured": bool(openai_key),
        "openai_key_suspicious": openai_suspicious,
        "dashscope_configured": bool((s.dashscope_api_key or "").strip()),
    }
