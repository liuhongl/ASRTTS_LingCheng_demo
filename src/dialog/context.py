"""
对话上下文：在一次外呼 Job 内维护结构化状态，供工具函数或后续系统集成。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class ConversationContext:
    """
    单次通话会话上下文（内存态）。

    生产环境可将同一 call_id 的更新异步写入 Redis / 数据库，本模块仅提供清晰的数据结构。
    """

    call_id: str
    room_name: str
    scenario: str | None = None
    extra_notes: str | None = None
    slots: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def merge_slots(self, data: dict[str, Any]) -> None:
        """合并槽位信息（如问卷答案、预约时间）。"""
        self.slots.update(data)
