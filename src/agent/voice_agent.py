"""
语音 Agent Worker：基于 LiveKit Agents 的 STT → LLM → TTS 实时管线，
内置多语言轮次检测、VAD 与可恢复式打断（Barge-in）。

运行方式（在项目根目录，已配置 .env）::

    python src/agent/voice_agent.py dev

或使用 ``python -m src.agent.voice_agent dev``（需将项目根目录加入 PYTHONPATH）。
"""

from __future__ import annotations

import json
import logging
from typing import Any

from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    JobProcess,
    MetricsCollectedEvent,
    TurnHandlingOptions,
    cli,
    inference,
    metrics,
    room_io,
    text_transforms,
)
from livekit.plugins.turn_detector.multilingual import MultilingualModel

from src.agent.prompts import build_system_prompt, format_user_profile_hint
from src.agent.tools import default_tools
from src.config.settings import configure_logging, get_settings
from src.pipeline.asr import build_stt
from src.pipeline.tts import build_tts
from src.pipeline.vad import load_vad

logger = logging.getLogger("outbound-voice-agent")

# 模块导入时解析一次 agent_name，须与 REST 外呼使用的 LIVEKIT_AGENT_NAME 一致
_settings_snapshot = get_settings()


def _build_llm(settings: Any) -> Any:
    """根据配置构造 LLM：千问 DashScope（默认）、直连 OpenAI 或 LiveKit Inference。"""
    if settings.voice_pipeline_mode == "livekit_inference":
        return inference.LLM(settings.livekit_inference_llm)

    from livekit.plugins import openai as openai_plugin

    if settings.llm_provider == "qianwen":
        if not settings.dashscope_api_key:
            raise RuntimeError("LLM_PROVIDER=qianwen 时需要配置 DASHSCOPE_API_KEY")
        return openai_plugin.LLM(
            model=settings.dashscope_llm_model,
            api_key=settings.dashscope_api_key,
            base_url=settings.dashscope_base_url,
            timeout=30.0,
            max_retries=2,
        )

    if not settings.openai_api_key:
        raise RuntimeError("LLM_PROVIDER=openai 时需要配置 OPENAI_API_KEY")

    return openai_plugin.LLM(
        model=settings.openai_llm_model,
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url or None,
        timeout=30.0,
        max_retries=2,
    )


def _parse_job_metadata(raw: str) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {"raw": raw}
    except json.JSONDecodeError:
        logger.warning("Job metadata 非 JSON，将按原始字符串保留")
        return {"raw": raw}


class OutboundVoiceAgent(Agent):
    """
    外呼专用 Agent：系统提示由场景与业务 metadata 动态生成，工具包含挂断与结构化记录。
    """

    def __init__(self, instructions: str) -> None:
        super().__init__(instructions=instructions, tools=default_tools())

    async def on_enter(self) -> None:
        # 接入会话后主动开声，避免用户接听后长时间无反馈
        strict = get_settings().voice_strict_turns
        self.session.generate_reply(
            instructions=(
                "用一两句简短、口语化的普通话问候，确认对方是否方便通话并说明来意；"
                "表达连贯一口气说完，少用逗号切碎句子，不要长篇铺垫。"
            ),
            allow_interruptions=not strict,
        )


server = AgentServer()


def prewarm(proc: JobProcess) -> None:
    """
    Worker 进程预热：配置日志、校验密钥、加载 VAD 模型（避免每个 Job 重复加载）。
    """
    st = get_settings()
    configure_logging(st.log_level)
    try:
        st.validate_voice_keys()
    except RuntimeError as exc:
        logger.error("语音管线配置错误: %s", exc)
        raise
    proc.userdata["vad"] = load_vad()


server.setup_fnc = prewarm


@server.rtc_session(agent_name=_settings_snapshot.livekit_agent_name)
async def entrypoint(ctx: JobContext) -> None:
    """
    LiveKit Job 入口：为当前房间创建 ``AgentSession``，启用流式 STT/LLM/TTS 与打断策略。
    """
    settings = get_settings()
    ctx.log_context_fields = {
        "room": ctx.room.name,
        "job_id": ctx.job.id,
    }

    meta = _parse_job_metadata(ctx.job.metadata)
    scenario = meta.get("scenario") if isinstance(meta.get("scenario"), str) else None
    extra_prompt = meta.get("extra_prompt") if isinstance(meta.get("extra_prompt"), str) else None
    profile_hint = format_user_profile_hint(meta)
    merged_extra_parts: list[str] = []
    if extra_prompt:
        merged_extra_parts.append(extra_prompt)
    if profile_hint:
        merged_extra_parts.append(profile_hint)
    merged_extra = "\n".join(merged_extra_parts) if merged_extra_parts else None

    instructions = build_system_prompt(scenario, merged_extra)
    logger.info(
        "启动语音会话 | room=%s | scenario=%s | call_id=%s",
        ctx.room.name,
        scenario,
        meta.get("call_id"),
    )

    try:
        stt = build_stt(settings)
        llm = _build_llm(settings)
        tts = build_tts(settings)
    except Exception as exc:
        logger.exception("构建语音管线失败: %s", exc)
        raise

    # 严格轮次：关闭打断与抢占生成，更接近「一句说完再换对方」的电话感
    if settings.voice_strict_turns:
        turn_handling = TurnHandlingOptions(
            turn_detection=MultilingualModel(),
            interruption={"enabled": False},
        )
        preemptive_generation = False
    else:
        turn_handling = TurnHandlingOptions(
            turn_detection=MultilingualModel(),
            interruption={
                "resume_false_interruption": True,
                "false_interruption_timeout": 1.0,
            },
        )
        preemptive_generation = True

    session = AgentSession(
        stt=stt,
        llm=llm,
        tts=tts,
        vad=ctx.proc.userdata["vad"],
        turn_handling=turn_handling,
        preemptive_generation=preemptive_generation,
        # 给电话端 AEC 少许预热时间，减少自激与误打断
        aec_warmup_duration=settings.voice_aec_warmup_seconds,
        tts_text_transforms=[
            "filter_emoji",
            "filter_markdown",
            # 可按需添加品牌名读音替换
            text_transforms.replace({}),
        ],
    )

    @session.on("metrics_collected")
    def _on_metrics_collected(ev: MetricsCollectedEvent) -> None:
        metrics.log_metrics(ev.metrics)

    async def _log_usage() -> None:
        logger.info("会话结束 | usage=%s", session.usage)

    ctx.add_shutdown_callback(_log_usage)

    try:
        await session.start(
            agent=OutboundVoiceAgent(instructions=instructions),
            room=ctx.room,
            room_options=room_io.RoomOptions(
                audio_input=room_io.AudioInputOptions(),
            ),
        )
    except Exception as exc:
        logger.exception("AgentSession 运行异常: %s", exc)
        raise


if __name__ == "__main__":
    configure_logging(get_settings().log_level)
    cli.run_app(server)
