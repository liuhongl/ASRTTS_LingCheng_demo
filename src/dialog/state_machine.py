"""
外呼对话状态机：描述从拨号到结束的粗粒度阶段，便于监控与埋点。
"""

from __future__ import annotations

from enum import Enum, auto


class CallDialogPhase(Enum):
    """对话阶段（与 SIP 呼叫状态不同，仅描述 Agent 侧业务进度）。"""

    INIT = auto()
    GREETING = auto()
    QUALIFY = auto()
    MAIN_TASK = auto()
    CLOSING = auto()
    ENDED = auto()


class OutboundDialogStateMachine:
    """
    极简状态机：根据关键词或工具调用结果推进（可替换为更严格的显式转移表）。

    说明：实时语音中 LLM 本身承担大量“意图理解”，状态机主要用于运营指标与强制流程兜底。
    """

    def __init__(self) -> None:
        self.phase: CallDialogPhase = CallDialogPhase.INIT

    def start_greeting(self) -> None:
        self.phase = CallDialogPhase.GREETING

    def enter_main(self) -> None:
        self.phase = CallDialogPhase.MAIN_TASK

    def close(self) -> None:
        self.phase = CallDialogPhase.CLOSING

    def end(self) -> None:
        self.phase = CallDialogPhase.ENDED
