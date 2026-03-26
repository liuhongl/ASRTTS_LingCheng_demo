"""
对话记忆：滑动窗口保存多轮文本，用于摘要或回灌 LLM（控制 Token 与延迟）。
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Deque, Literal


@dataclass
class TurnRecord:
    """单轮对话记录。"""

    role: Literal["user", "assistant", "system"]
    text: str
    ts: datetime


class ConversationMemory:
    """固定窗口的记忆缓冲区（线程不安全，请在同一 asyncio 任务内使用）。"""

    def __init__(self, max_turns: int = 20) -> None:
        self._max_turns = max_turns
        self._turns: Deque[TurnRecord] = deque(maxlen=max_turns)

    def append(self, role: Literal["user", "assistant", "system"], text: str) -> None:
        self._turns.append(
            TurnRecord(role=role, text=text, ts=datetime.now(timezone.utc)),
        )

    def as_chat_messages(self) -> list[dict[str, str]]:
        """转换为常见 Chat API 的 message 列表格式。"""
        return [{"role": t.role, "content": t.text} for t in self._turns]
