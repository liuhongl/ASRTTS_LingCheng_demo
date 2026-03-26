#!/usr/bin/env python3
"""
命令行快速发起外呼（不经过 HTTP），便于联调 LiveKit + SIP。

用法::

    export PYTHONPATH=.
    python scripts/make_call.py +8613800138000 satisfaction_survey
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

# 确保可从项目根导入 ``src`` 包
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from src.config.settings import configure_logging, get_settings
from src.telephony.call_manager import CallManager


async def _main(phone: str, scenario: str | None) -> None:
    configure_logging(get_settings().log_level)
    mgr = CallManager(get_settings())
    rec = await mgr.start_outbound_call(phone_e164=phone, scenario=scenario)
    print(f"已发起外呼 call_id={rec.call_id} room={rec.room_name} status={rec.status.value}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="LiveKit SIP 外呼测试脚本")
    parser.add_argument("phone_e164", help="E.164 号码")
    parser.add_argument("scenario", nargs="?", default=None, help="场景键（可选）")
    args = parser.parse_args()
    asyncio.run(_main(args.phone_e164, args.scenario))
