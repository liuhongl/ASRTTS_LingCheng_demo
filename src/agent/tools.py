"""
Agent 可调用的工具：结构化记录、结束通话等。
"""

from __future__ import annotations

import json
import logging
from typing import Any

from livekit.agents import RunContext
from livekit.agents.beta import EndCallTool
from livekit.agents.llm import function_tool

logger = logging.getLogger(__name__)


@function_tool()
async def record_structured_note(context: RunContext, title: str, content_json: str) -> str:
    """
    将外呼过程中的关键信息以 JSON 字符串形式记录下来，便于后续 CRM / 工单系统对接。

    :param title: 摘要标题，例如 survey_result、appointment_intent。
    :param content_json: 合法 JSON 字符串，描述结构化字段。
    """
    try:
        parsed: Any = json.loads(content_json)
    except json.JSONDecodeError as exc:
        logger.warning("record_structured_note JSON 解析失败: %s", exc)
        return "记录失败：content_json 不是合法 JSON。"

    logger.info("结构化外呼记录 | title=%s | content=%s", title, parsed)
    return "已记录，可继续对话或结束通话。"


def default_tools() -> list[Any]:
    """默认工具列表：结束通话 + 结构化记录。"""
    return [EndCallTool(), record_structured_note]
