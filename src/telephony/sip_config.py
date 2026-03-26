"""
SIP Trunk 与运营商侧配置说明（应用仅持有 LiveKit 侧的 Trunk ID）。

Twilio 典型步骤（摘要）：
1. 在 Twilio 控制台购买或使用已有号码，启用 Elastic SIP Trunking。
2. 配置 Trunk 的 Termination（出局）与认证方式（IP ACL 或 Credential）。
3. 在 LiveKit Cloud / 自建 LiveKit 的「Telephony」中创建 Outbound Trunk，填入 Twilio SIP 域、认证信息，
   保存后得到以 ``ST_`` 开头的 ``SIP_OUTBOUND_TRUNK_ID``，写入本项目的 .env。

Telnyx、带宽等其它运营商流程类似：核心是 LiveKit 作为 SIP 客户端注册到你的 Trunk。

官方文档：https://docs.livekit.io/sip/outbound-calls/
"""

from __future__ import annotations

from src.config.settings import Settings


def assert_outbound_trunk_configured(settings: Settings) -> None:
    """启动前校验出站 Trunk ID 格式，尽早失败。"""
    tid = settings.sip_outbound_trunk_id.strip()
    if not tid.startswith("ST_"):
        raise ValueError(
            "SIP_OUTBOUND_TRUNK_ID 应以 ST_ 开头（LiveKit 控制台分配的 Outbound Trunk ID）。"
            "若使用其它环境，请确认文档要求的格式。"
        )
