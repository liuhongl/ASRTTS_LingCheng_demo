"""
呼叫管理：创建 Agent Dispatch、发起 SIP 外呼、挂断（删除房间）、并发安全的呼叫记录。

说明：
- 真实 SIP 振铃/接通状态由 LiveKit 与运营商侧事件驱动；本模块在控制面维护「已发起外呼」状态，
  生产环境建议订阅 LiveKit Webhook 将状态推进到 RINGING / ANSWERED。
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from livekit import api

from src.config.settings import Settings
from src.telephony.sip_config import assert_outbound_trunk_configured

logger = logging.getLogger(__name__)


class CallStatus(str, Enum):
    """控制面呼叫记录状态（简化版）。"""

    QUEUED = "queued"
    DISPATCHING = "dispatching"
    DIALING = "dialing"
    ACTIVE = "active"
    ENDED = "ended"
    FAILED = "failed"


@dataclass
class CallRecord:
    """单次外呼记录，供 REST API 查询。"""

    call_id: str
    room_name: str
    phone_e164: str
    scenario: str | None
    status: CallStatus
    error_message: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class CallManager:
    """
    外呼管理器：封装 LiveKit API，支持多路并发（单进程内 asyncio 锁 + 字典）。

    多实例部署时请改为 Redis / 数据库 + 分布式锁，避免呼叫记录分裂。
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._lock = asyncio.Lock()
        self._calls: dict[str, CallRecord] = {}
        assert_outbound_trunk_configured(settings)

    def _touch(self, rec: CallRecord) -> None:
        rec.updated_at = datetime.now(timezone.utc)

    async def _persist_and_return(self, record: CallRecord) -> CallRecord:
        async with self._lock:
            self._calls[record.call_id] = record
        return record

    async def start_outbound_call(
        self,
        phone_e164: str,
        scenario: str | None = None,
        extra_prompt: str | None = None,
        attributes: dict[str, Any] | None = None,
    ) -> CallRecord:
        """
        发起外呼：
        1. 创建唯一房间名与 call_id；
        2. ``CreateAgentDispatch`` 显式调度 Worker（需配置 agent_name）；
        3. ``CreateSIPParticipant`` 经出站 Trunk 拨号。

        :param phone_e164: E.164 号码，例如 +8613800138000。
        :param scenario: 场景键，写入 Job metadata，供 Agent 选择提示词。
        :param extra_prompt: 附加业务说明，写入 metadata。
        :param attributes: 额外自定义字段，写入 metadata。
        """
        call_id = str(uuid.uuid4())
        room_name = f"ob-{call_id}"
        record = CallRecord(
            call_id=call_id,
            room_name=room_name,
            phone_e164=phone_e164,
            scenario=scenario,
            status=CallStatus.QUEUED,
            metadata={"attributes": attributes or {}},
        )
        await self._persist_and_return(record)

        payload: dict[str, Any] = {
            "call_id": call_id,
            "room_name": room_name,
            "phone_e164": phone_e164,
            "scenario": scenario,
            "extra_prompt": extra_prompt,
            "attributes": attributes or {},
        }
        metadata_str = json.dumps(payload, ensure_ascii=False)

        lkapi = api.LiveKitAPI(
            self._settings.livekit_url,
            self._settings.livekit_api_key,
            self._settings.livekit_api_secret,
        )

        try:
            async with self._lock:
                r = self._calls[call_id]
                r.status = CallStatus.DISPATCHING
                self._touch(r)

            logger.info(
                "创建 Agent Dispatch | room=%s | agent=%s",
                room_name,
                self._settings.livekit_agent_name,
            )
            await lkapi.agent_dispatch.create_dispatch(
                api.CreateAgentDispatchRequest(
                    agent_name=self._settings.livekit_agent_name,
                    room=room_name,
                    metadata=metadata_str,
                ),
            )

            async with self._lock:
                r = self._calls[call_id]
                r.status = CallStatus.DIALING
                self._touch(r)

            logger.info("发起 SIP 外呼 | room=%s | to=%s", room_name, phone_e164)
            await lkapi.sip.create_sip_participant(
                api.CreateSIPParticipantRequest(
                    sip_trunk_id=self._settings.sip_outbound_trunk_id,
                    sip_call_to=phone_e164,
                    room_name=room_name,
                    participant_identity=f"sip-{call_id}",
                    wait_until_answered=self._settings.sip_wait_until_answered,
                ),
            )

            async with self._lock:
                r = self._calls[call_id]
                r.status = CallStatus.ACTIVE
                self._touch(r)

        except Exception as exc:
            logger.exception("外呼失败 | call_id=%s", call_id)
            async with self._lock:
                if call_id in self._calls:
                    r = self._calls[call_id]
                    r.status = CallStatus.FAILED
                    r.error_message = str(exc)
                    self._touch(r)
            # 尽力清理房间，避免残留无人房间占用资源
            try:
                await lkapi.room.delete_room(api.DeleteRoomRequest(room=room_name))
            except Exception as cleanup_exc:
                logger.warning("外呼失败后删除房间未成功: %s", cleanup_exc)
            raise

        finally:
            await lkapi.aclose()

        return self._calls[call_id]

    async def hangup(self, call_id: str) -> CallRecord:
        """
        挂断：删除 LiveKit 房间，使 SIP 与 Agent 会话结束。
        """
        async with self._lock:
            if call_id not in self._calls:
                raise KeyError(call_id)
            rec = self._calls[call_id]
            room_name = rec.room_name

        lkapi = api.LiveKitAPI(
            self._settings.livekit_url,
            self._settings.livekit_api_key,
            self._settings.livekit_api_secret,
        )
        try:
            await lkapi.room.delete_room(api.DeleteRoomRequest(room=room_name))
        finally:
            await lkapi.aclose()

        async with self._lock:
            rec = self._calls[call_id]
            rec.status = CallStatus.ENDED
            rec.error_message = None
            self._touch(rec)
            return rec

    async def get_status(self, call_id: str) -> CallRecord:
        async with self._lock:
            if call_id not in self._calls:
                raise KeyError(call_id)
            return self._calls[call_id]

    async def list_calls(self) -> list[CallRecord]:
        async with self._lock:
            return list(self._calls.values())
