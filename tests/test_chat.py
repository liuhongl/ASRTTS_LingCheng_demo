from __future__ import annotations

from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from src.api.server import app
from src.config.settings import get_settings


def _clear_cache() -> None:
    get_settings.cache_clear()


def test_chat_config() -> None:
    _clear_cache()
    with TestClient(app) as client:
        r = client.get("/api/chat/config")
    assert r.status_code == 200
    body = r.json()
    assert "default_model" in body
    assert body["openai_configured"] is True


def test_system_preset_unknown() -> None:
    _clear_cache()
    with TestClient(app) as client:
        r = client.get("/api/chat/system-preset/not_a_real_key")
    assert r.status_code == 404


def test_system_preset_notification() -> None:
    _clear_cache()
    with TestClient(app) as client:
        r = client.get("/api/chat/system-preset/notification")
    assert r.status_code == 200
    assert "通知" in r.json()["system_prompt"]


def test_chat_turn_validation_last_not_user() -> None:
    _clear_cache()
    with TestClient(app) as client:
        r = client.post(
            "/api/chat/turn",
            json={"messages": [{"role": "assistant", "content": "只有助手"}]},
        )
    assert r.status_code == 422


@patch("src.api.chat_routes._openai_chat_completion", new_callable=AsyncMock)
def test_chat_turn_success(mock_completion: AsyncMock) -> None:
    _clear_cache()
    mock_completion.return_value = "助手测试回复"
    with TestClient(app) as client:
        r = client.post(
            "/api/chat/turn",
            json={
                "system_prompt": "你是单元测试助手。",
                "messages": [{"role": "user", "content": "你好"}],
            },
        )
    assert r.status_code == 200
    assert r.json()["role"] == "assistant"
    assert r.json()["content"] == "助手测试回复"
    mock_completion.assert_awaited_once()
