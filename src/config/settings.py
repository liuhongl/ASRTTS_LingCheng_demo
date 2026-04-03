"""
全局配置：通过环境变量注入，便于在不同环境切换 ASR/TTS/LLM 与 LiveKit 参数。
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict



class Settings(BaseSettings):
    """应用与 Worker 共用配置（读取 .env 与环境变量）。"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    livekit_url: str = Field(..., alias="LIVEKIT_URL")
    livekit_api_key: str = Field(..., alias="LIVEKIT_API_KEY")
    livekit_api_secret: str = Field(..., alias="LIVEKIT_API_SECRET")
    livekit_agent_name: str = Field("outbound-voice-agent", alias="LIVEKIT_AGENT_NAME")

    sip_outbound_trunk_id: str = Field(..., alias="SIP_OUTBOUND_TRUNK_ID")
    sip_wait_until_answered: bool = Field(True, alias="SIP_WAIT_UNTIL_ANSWERED")

    voice_pipeline_mode: Literal["direct", "livekit_inference"] = Field(
        "direct",
        alias="VOICE_PIPELINE_MODE",
    )

    deepgram_api_key: str | None = Field(None, alias="DEEPGRAM_API_KEY")
    deepgram_model: str = Field("nova-3", alias="DEEPGRAM_MODEL")
    deepgram_language: str = Field("zh-CN", alias="DEEPGRAM_LANGUAGE")

    # direct 模式下语音识别：deepgram（默认）或 OpenAI 转写/Realtime 转写
    stt_provider: Literal["deepgram", "openai"] = Field("deepgram", alias="STT_PROVIDER")
    openai_stt_model: str = Field("gpt-4o-mini-transcribe", alias="OPENAI_STT_MODEL")
    openai_stt_language: str = Field("zh", alias="OPENAI_STT_LANGUAGE")
    openai_stt_use_realtime: bool = Field(False, alias="OPENAI_STT_USE_REALTIME")

    openai_api_key: str | None = Field(None, alias="OPENAI_API_KEY")
    # 留空则使用官方 api.openai.com；兼容 DeepSeek 等 OpenAI 格式网关
    openai_base_url: str | None = Field(None, alias="OPENAI_BASE_URL")
    openai_llm_model: str = Field("gpt-4o-mini", alias="OPENAI_LLM_MODEL")

    # LLM 提供方：openai 或 qianwen（阿里云百炼 DashScope 千问）
    llm_provider: Literal["openai", "qianwen"] = Field("qianwen", alias="LLM_PROVIDER")
    openai_tts_model: str = Field("gpt-4o-mini-tts", alias="OPENAI_TTS_MODEL")
    # nova / shimmer 等通常比 alloy 略偏「有温度」，可按账号可用音色列表调整
    openai_tts_voice: str = Field("nova", alias="OPENAI_TTS_VOICE")
    # OpenAI TTS 语速（约 0.25–4.0）；仍可在 .env 用 OPENAI_TTS_SPEED 覆盖
    openai_tts_speed: float = Field(3.0, ge=0.25, le=4.0, alias="OPENAI_TTS_SPEED")
    # 电话线路 AEC 预热（秒）；过短可能增加回声误触发，过长会拖慢首轮开声
    voice_aec_warmup_seconds: float = Field(2.0, ge=0.5, le=15.0, alias="VOICE_AEC_WARMUP_SECONDS")

    livekit_inference_stt: str = Field("deepgram/nova-3", alias="LIVEKIT_INFERENCE_STT")
    livekit_inference_llm: str = Field("openai/gpt-4.1-mini", alias="LIVEKIT_INFERENCE_LLM")
    livekit_inference_tts: str = Field("cartesia/sonic-3", alias="LIVEKIT_INFERENCE_TTS")
    livekit_inference_tts_voice: str = Field(
        "9626c31c-bec5-4cca-baa8-f8ba9e84c8bc",
        alias="LIVEKIT_INFERENCE_TTS_VOICE",
    )

    # TTS 提供方：openai 或 qianwen（阿里云百炼 DashScope CosyVoice）
    tts_provider: Literal["openai", "qianwen"] = Field("qianwen", alias="TTS_PROVIDER")

    # 千问（DashScope）通用配置——LLM 与 TTS 共用同一 API Key
    dashscope_api_key: str | None = Field(None, alias="DASHSCOPE_API_KEY")
    # DashScope LLM 接口地址；中国内地换成 https://dashscope.aliyuncs.com/compatible-mode/v1
    dashscope_base_url: str = Field(
        "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        alias="DASHSCOPE_BASE_URL",
    )
    # DashScope TTS WebSocket 地址；中国内地换成 wss://dashscope.aliyuncs.com/api-ws/v1/inference
    dashscope_tts_ws_url: str = Field(
        "wss://dashscope-intl.aliyuncs.com/api-ws/v1/inference",
        alias="DASHSCOPE_TTS_WS_URL",
    )
    # 千问 LLM 模型：qwen-turbo（快速）/ qwen-plus（均衡）/ qwen-max（高质量）
    dashscope_llm_model: str = Field("qwen-plus", alias="DASHSCOPE_LLM_MODEL")

    # 千问 TTS（DashScope CosyVoice）配置
    # 推荐模型：cosyvoice-v3-flash（快速）/ cosyvoice-v3-plus（高质量）
    dashscope_tts_model: str = Field("cosyvoice-v3-flash", alias="DASHSCOPE_TTS_MODEL")
    # 音色参考：https://help.aliyun.com/zh/model-studio/cosyvoice-voice-list
    # 常用中文音色：longhua（女）/ longanyang（男）/ zhiqi（女）/ zhichu（女）
    dashscope_tts_voice: str = Field("longhua", alias="DASHSCOPE_TTS_VOICE")
    # DashScope TTS 语速（0.5–2.0）；1.0 为标准速率
    dashscope_tts_speed: float = Field(1.2, ge=0.5, le=2.0, alias="DASHSCOPE_TTS_SPEED")

    api_host: str = Field("0.0.0.0", alias="API_HOST")
    api_port: int = Field(8080, alias="API_PORT")
    log_level: str = Field("INFO", alias="LOG_LEVEL")

    # True：关闭用户打断 AI 播报（更接近「你说完一句 → AI 再说一句」的电话轮次）
    voice_strict_turns: bool = Field(False, alias="VOICE_STRICT_TURNS")

    @field_validator("sip_outbound_trunk_id")
    @classmethod
    def trunk_id_nonempty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("SIP_OUTBOUND_TRUNK_ID 不能为空")
        return v.strip()

    def validate_voice_keys(self) -> None:
        """在启动 Worker 前校验直连模式下的密钥是否齐全。"""
        if self.voice_pipeline_mode != "direct":
            return
        missing: list[str] = []
        if self.stt_provider == "deepgram" and not self.deepgram_api_key:
            missing.append("DEEPGRAM_API_KEY")
        # LLM 密钥
        if self.llm_provider == "qianwen":
            if not self.dashscope_api_key:
                missing.append("DASHSCOPE_API_KEY (LLM)")
        else:
            if not self.openai_api_key:
                missing.append("OPENAI_API_KEY")
        # TTS 密钥（qianwen 时复用 DASHSCOPE_API_KEY，已在 LLM 段检测）
        if self.tts_provider == "qianwen" and self.llm_provider != "qianwen":
            if not self.dashscope_api_key:
                missing.append("DASHSCOPE_API_KEY (TTS)")
        elif self.tts_provider == "openai" and self.llm_provider != "openai":
            if not self.openai_api_key:
                missing.append("OPENAI_API_KEY (TTS)")
        if missing:
            raise RuntimeError(
                "VOICE_PIPELINE_MODE=direct 时需要配置: " + ", ".join(missing)
            )


@lru_cache
def get_settings() -> Settings:
    """进程内单例配置，避免重复解析环境变量。"""
    return Settings()


def configure_logging(level_name: str | None = None) -> None:
    """统一日志格式：便于检索 call_id、room、场景等字段。"""
    level = getattr(logging, (level_name or get_settings().log_level).upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
