"""
语音合成（TTS）配置：OpenAI TTS 直连或 LiveKit Inference（如 Cartesia）。
"""

from __future__ import annotations

from typing import Any

from livekit.agents import inference

from src.config.settings import Settings


def build_tts(settings: Settings) -> Any:
    """
    构造 TTS 实例。

    OpenAI `gpt-4o-mini-tts` 等模型可通过 instructions 控制语气；中文播报需提示“用普通话”。
    """
    if settings.voice_pipeline_mode == "livekit_inference":
        return inference.TTS(
            settings.livekit_inference_tts,
            voice=settings.livekit_inference_tts_voice,
        )

    if not settings.openai_api_key:
        raise RuntimeError("direct 模式需要配置 OPENAI_API_KEY")

    from livekit.plugins import openai

    return openai.TTS(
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
