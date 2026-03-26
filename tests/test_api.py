from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from src.api.server import app
from src.telephony.call_manager import CallRecord, CallStatus


def test_health() -> None:
    with TestClient(app) as client:
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"


def test_start_call_uses_manager() -> None:
    now = datetime.now(timezone.utc)
    fake_rec = CallRecord(
        call_id="cid-1",
        room_name="ob-cid-1",
        phone_e164="+8613800138000",
        scenario="notification",
        status=CallStatus.ACTIVE,
        created_at=now,
        updated_at=now,
    )
    mock_mgr = AsyncMock()
    mock_mgr.start_outbound_call = AsyncMock(return_value=fake_rec)

    with TestClient(app) as client:
        app.state.call_manager = mock_mgr
        r = client.post(
            "/api/call",
            json={
                "phone_e164": "+8613800138000",
                "scenario": "notification",
                "extra_prompt": "提醒明日会议",
            },
        )
    assert r.status_code == 200
    body = r.json()
    assert body["call_id"] == "cid-1"
    mock_mgr.start_outbound_call.assert_awaited_once()


def test_root_redirects_to_test_ui() -> None:
    with TestClient(app, follow_redirects=False) as client:
        r = client.get("/")
    assert r.status_code in (301, 302, 303, 307, 308)
    loc = r.headers.get("location") or ""
    assert "/test-ui/" in loc


def test_scenarios_list() -> None:
    with TestClient(app) as client:
        r = client.get("/api/scenarios")
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data, list)
    keys = [item["key"] for item in data]
    assert "default" in keys
    assert all("title" in item and "description" in item for item in data)


def test_list_calls_empty() -> None:
    mock_mgr = AsyncMock()
    mock_mgr.list_calls = AsyncMock(return_value=[])

    with TestClient(app) as client:
        app.state.call_manager = mock_mgr
        r = client.get("/api/calls")
    assert r.status_code == 200
    assert r.json() == []
