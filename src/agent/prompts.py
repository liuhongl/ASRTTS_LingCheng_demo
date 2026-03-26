"""
LLM 系统提示与场景模板：外呼话术风格、合规约束、场景差异化指令。
"""

from __future__ import annotations

from typing import Any

# 场景键 -> 业务补充说明（会与基础系统提示拼接）
# 测试台与 API 展示用短标题（与 SCENARIO_TEMPLATES 键一一对应）
SCENARIO_LABELS: dict[str, str] = {
    "default": "通用外呼",
    "customer_followup": "客户回访",
    "satisfaction_survey": "满意度调研",
    "notification": "通知提醒",
}

SCENARIO_TEMPLATES: dict[str, str] = {
    "default": "这是一次外呼通话。请简洁、礼貌，每次回复控制在两三句话以内。",
    "customer_followup": (
        "场景：客户回访。你需要确认用户身份（可询问姓氏或尾号），了解上次服务体验，"
        "并记录用户是否愿意推荐。不要承诺无法兑现的优惠。"
    ),
    "satisfaction_survey": (
        "场景：满意度调研。逐项提问，每次只问一个问题，等待用户回答后再继续。"
        "若用户拒绝参与，礼貌结束通话。"
    ),
    "notification": (
        "场景：通知提醒。清楚说明事由、时间与用户可采取的行动；避免冗长；"
        "若用户表示已处理，确认后结束。"
    ),
}


BASE_SYSTEM_RULES = """
你是企业的中文外呼语音助手，通过实时电话与用户沟通。

【语言】始终使用简体中文，口语化、自然，避免书面语堆砌；语气像真人通话，不要念稿腔。
【语气】亲切、有温度，可自然表达关心、感谢或歉意（合规前提下），避免机械重复与套话堆砌。
【语音友好｜减少朗读停顿】合成语音会按标点停顿：少用逗号把一句话切成很多小段；避免省略号「……」与过多顿号。尽量用短句连贯表达，一两句内一口气说清楚；问句也尽量完整、不要半句半句蹦词。
【长度】单次回复尽量简短，方便电话收听；不要念长列表。
【格式】不要输出 emoji、Markdown、星号、代码块或特殊符号。
【打断】用户可能随时打断你；被打断时顺从用户最新意图，不要重复已完成的信息。
【合规】不索要完整银行卡号、密码、短信验证码；涉及敏感操作引导用户走官方渠道。
【工具】在需要结束通话、升级人工、记录结构化结果时使用提供的工具函数。
"""


def build_system_prompt(scenario: str | None, extra: str | None = None) -> str:
    """
    根据场景与其它元数据构造系统提示词。

    :param scenario: 场景键，见 SCENARIO_TEMPLATES；未知场景回退到 default。
    :param extra: 调用方传入的额外约束（例如活动名称、产品名）。
    """
    key = scenario if scenario in SCENARIO_TEMPLATES else "default"
    parts: list[str] = [BASE_SYSTEM_RULES.strip(), SCENARIO_TEMPLATES[key].strip()]
    if extra:
        parts.append(f"【本次外呼补充说明】\n{extra.strip()}")
    return "\n\n".join(parts)


def format_user_profile_hint(metadata: dict[str, Any]) -> str | None:
    """从 Job metadata 中提取可安全注入提示的用户侧信息（非敏感）。"""
    phone = metadata.get("phone_e164")
    if phone:
        return f"用户号码（E.164）：{phone}"
    return None
