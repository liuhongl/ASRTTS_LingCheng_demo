from __future__ import annotations

from fastapi.testclient import TestClient

from src.api.server import app
from src.config.settings import get_settings


def _clear() -> None:
    get_settings.cache_clear()


def test_voice_sim_config() -> None:
    _clear()
    with TestClient(app) as client:
        r = client.get("/api/voice-sim/config")
    assert r.status_code == 200
    body = r.json()
    assert body["openai_configured"] is True
    assert "default_stt_model" in body


def test_transcribe_empty_file() -> None:
    _clear()
    with TestClient(app) as client:
        r = client.post(
            "/api/voice-sim/transcribe",
            files={"file": ("x.webm", b"", "audio/webm")},
            data={"language": "zh"},
        )
    assert r.status_code == 400
