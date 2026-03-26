"""
语音活动检测（VAD）：与 Turn Detector 协同，实现轮次切分与用户打断（Barge-in）。
"""

from __future__ import annotations

from typing import Any

from livekit.plugins import silero


def load_vad() -> Any:
    """
    加载 Silero VAD 模型（在 Worker prewarm 阶段调用，避免每个 Job 重复 IO）。
    """
    return silero.VAD.load()
