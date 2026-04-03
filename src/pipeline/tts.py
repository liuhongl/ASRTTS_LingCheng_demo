"""
语音合成（TTS）配置：千问 CosyVoice（默认）、OpenAI TTS 直连或 LiveKit Inference（如 Cartesia）。
"""

from __future__ import annotations

from typing import Any

from livekit.agents import inference

from src.config.settings import Settings


def build_tts(settings: Settings) -> Any:
    """
    构造 TTS 实例。

    TTS_PROVIDER=qianwen（默认）：使用阿里云百炼 DashScope CosyVoice，
    经 OpenAI 兼容接口接入，无需更换 LiveKit 插件。
    TTS_PROVIDER=openai：使用 OpenAI TTS，支持 instructions 控制语气。
    """
    if settings.voice_pipeline_mode == "livekit_inference":
        return inference.TTS(
            settings.livekit_inference_tts,
            voice=settings.livekit_inference_tts_voice,
        )

    from livekit.plugins import openai as openai_plugin

    if settings.tts_provider == "qianwen":
        if not settings.dashscope_api_key:
            raise RuntimeError("TTS_PROVIDER=qianwen 时需要配置 DASHSCOPE_API_KEY")
        return openai_plugin.TTS(
            model=settings.dashscope_tts_model,
            voice=settings.dashscope_tts_voice,
            speed=settings.dashscope_tts_speed,
            api_key=settings.dashscope_api_key,
            base_url=settings.dashscope_base_url,
        )

    if not settings.openai_api_key:
        raise RuntimeError("TTS_PROVIDER=openai 时需要配置 OPENAI_API_KEY")

    return openai_plugin.TTS(
        model=settings.openai_tts_model,
        voice=settings.openai_tts_voice,
        speed=settings.openai_tts_speed,
        api_key=settings.openai_api_key,
        instructions=(
            "用自然、有感情的普通话，像亲切的一线同事在电话里沟通：语气温暖、有轻重；"
            "整体连贯流畅，减少句内拖音与不必要的「念一句顿一下」；该强调处略加重即可。"
            "不要播音腔；电话场景吐字清晰，跟紧较高语速仍要让用户听得清。"
        ),
    )
