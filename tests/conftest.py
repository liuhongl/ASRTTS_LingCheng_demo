"""
测试夹具：为 Settings / CallManager 提供最小环境变量，避免导入阶段失败。
"""

from __future__ import annotations

import os

# 必须在导入 ``src.*`` 之前写入，故放在模块顶层（pytest 会先加载 conftest）
os.environ.setdefault("LIVEKIT_URL", "wss://test.example.com")
os.environ.setdefault("LIVEKIT_API_KEY", "test-key")
os.environ.setdefault("LIVEKIT_API_SECRET", "test-secret")
os.environ.setdefault("SIP_OUTBOUND_TRUNK_ID", "ST_testtrunk")
os.environ.setdefault("DEEPGRAM_API_KEY", "dg-test")
os.environ.setdefault("OPENAI_API_KEY", "oa-test")
