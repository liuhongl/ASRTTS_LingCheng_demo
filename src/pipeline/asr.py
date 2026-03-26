"""
语音识别（ASR）配置：支持 Deepgram 直连或 LiveKit Inference。
"""

from __future__ import annotations

from typing import Any

from livekit.agents import inference

from src.config.settings import Settings


def build_stt(settings: Settings) -> Any:
    """
    构造 STT 实例。

    - direct + deepgram：Deepgram WebSocket 流式识别（中文建议 zh-CN）。
    - direct + openai：OpenAI 语音转文字（``gpt-4o-mini-transcribe`` / ``whisper-1`` 等）；
      非 Realtime 时为非流式，依赖 VAD 切段后整段识别。
    - livekit_inference：由 LiveKit 统一路由到托管模型（需项目开通 Inference）。
    """
    if settings.voice_pipeline_mode == "livekit_inference":
        return inference.STT(
            settings.livekit_inference_stt,
            language="multi",
        )

    if settings.stt_provider == "openai":
        if not settings.openai_api_key:
            raise RuntimeError("STT_PROVIDER=openai 时需要配置 OPENAI_API_KEY")
        from livekit.plugins import openai as lk_openai

        kwargs: dict[str, Any] = {
            "model": settings.openai_stt_model,
            "language": settings.openai_stt_language,
            "api_key": settings.openai_api_key,
            "use_realtime": settings.openai_stt_use_realtime,
        }
        if settings.openai_base_url:
            kwargs["base_url"] = settings.openai_base_url
        return lk_openai.STT(**kwargs)

    if not settings.deepgram_api_key:
        raise RuntimeError("STT_PROVIDER=deepgram 时需要配置 DEEPGRAM_API_KEY")

    from livekit.plugins import deepgram

    return deepgram.STT(
        model=settings.deepgram_model,
        language=settings.deepgram_language,
        interim_results=True,
        punctuate=True,
        smart_format=True,
        no_delay=True,
        api_key=settings.deepgram_api_key,
    )
