import pytest
from fastapi.testclient import TestClient

from meterbook.main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("METERBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("METERBOOK_STATIC_DIR", str(tmp_path / "no-frontend"))
    app = create_app(f"sqlite:///{tmp_path / 'test.sqlite'}", run_scheduler=False)
    return TestClient(app)


def test_fresh_installation_starts_the_assistant(client):
    body = client.get("/api/onboarding").json()
    assert body["state"] == "open"
    assert body["step"] is None
    assert body["auto_start"] is True


def test_existing_data_does_not_start_it(client):
    client.post("/api/properties", json={"title": "Haus", "currency": "EUR"})
    body = client.get("/api/onboarding").json()
    assert body["state"] == "open"
    assert body["auto_start"] is False


def test_progress_is_stored(client):
    r = client.put("/api/onboarding", json={"state": "started", "step": "meters"})
    assert r.status_code == 200
    body = client.get("/api/onboarding").json()
    assert body["state"] == "started" and body["step"] == "meters"
    assert body["updated_at"] is not None
    assert body["auto_start"] is False


def test_done_and_skipped_drop_the_step(client):
    client.put("/api/onboarding", json={"state": "started", "step": "ha"})
    body = client.put("/api/onboarding", json={"state": "done", "step": "ha"}).json()
    assert body["state"] == "done" and body["step"] is None
    body = client.put("/api/onboarding", json={"state": "skipped"}).json()
    assert body["state"] == "skipped" and body["auto_start"] is False


def test_unknown_state_is_rejected(client):
    assert client.put("/api/onboarding", json={"state": "maybe"}).status_code == 422


def test_reminder_can_be_hidden_and_comes_back_when_continued(client):
    """The overview's "setup not finished" reminder can be dismissed; the step is kept, and the
    reminder returns once the assistant saves its next step."""
    client.put("/api/onboarding", json={"state": "started", "step": "ha"})
    body = client.put("/api/onboarding", json={"state": "started", "step": "ha", "reminder_hidden": True}).json()
    assert body["reminder_hidden"] is True and body["step"] == "ha"
    assert client.get("/api/onboarding").json()["reminder_hidden"] is True
    body = client.put("/api/onboarding", json={"state": "started", "step": "location"}).json()
    assert body["reminder_hidden"] is False
