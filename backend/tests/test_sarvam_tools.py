"""Tests for the Sarvam voice-agent tool API (auth, caller-ID handling, response shaping)."""

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.apis import sarvam_tools
from app.apis.sarvam_tools import normalize_indian_mobile
from app.core.config import settings

TOKEN = "test-token-123"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


class FakeTool:
    """Stands in for a tool function: records kwargs, returns a canned JSON string."""

    __name__ = "fake"

    def __init__(self, result):
        self.result = result
        self.calls = []

    def __call__(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.result, Exception):
            raise self.result
        return json.dumps(self.result)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "SARVAM_TOOL_TOKEN", TOKEN)
    app = FastAPI()
    app.include_router(sarvam_tools.router, prefix="/api/sarvam/tools")
    return TestClient(app)


def test_rejects_missing_and_wrong_token(client):
    body = {"caller_number": "+919876543210", "date": "2030-01-01"}
    assert client.post("/api/sarvam/tools/available_slots", json=body).status_code == 401
    bad = {"Authorization": "Bearer nope"}
    assert client.post("/api/sarvam/tools/available_slots", json=body, headers=bad).status_code == 401


def test_fails_closed_when_token_unconfigured(client, monkeypatch):
    monkeypatch.setattr(settings, "SARVAM_TOOL_TOKEN", "")
    body = {"caller_number": "+919876543210", "date": "2030-01-01"}
    assert client.post("/api/sarvam/tools/available_slots", json=body, headers=AUTH).status_code == 503
    # An empty bearer must not match an empty configured token.
    assert client.post("/api/sarvam/tools/available_slots", json=body,
                       headers={"Authorization": "Bearer "}).status_code == 503


@pytest.mark.parametrize("raw,expected", [
    ("+919876543210", "+919876543210"),
    ("919876543210", "+919876543210"),
    ("09876543210", "+919876543210"),
    ("98765 43210", "+919876543210"),
    ("+91 98765-43210", "+919876543210"),
    ("", ""),
    (None, ""),
])
def test_normalize_indian_mobile(raw, expected):
    assert normalize_indian_mobile(raw) == expected


def test_book_uses_caller_id_as_mobile(client, monkeypatch):
    fake = FakeTool({"success": True, "code": "SUCCESS", "payload": "Appointment created successfully with ID: 7, Token Number: 12"})
    monkeypatch.setattr(sarvam_tools.tools, "create_appointment_in_db", fake)
    r = client.post("/api/sarvam/tools/book_appointment", headers=AUTH, json={
        "caller_number": "+919876543210", "name": "Asha Rao", "appointment_type": "regular",
        "date": "2030-01-01", "time": "10:00:00", "notes": "fever",
    })
    assert r.status_code == 200
    assert r.json()["success"] is True
    assert "ID: 7" in r.json()["message"]
    assert fake.calls[0]["mobile_number"] == "+919876543210"


def test_cancel_and_reschedule_pass_caller_for_ownership(client, monkeypatch):
    cancel = FakeTool({"success": False, "code": "CANCELLATION_FAILED", "payload": "Failed to cancel appointment: not yours"})
    update = FakeTool({"success": True, "code": "SUCCESS", "payload": "Appointment updated successfully."})
    monkeypatch.setattr(sarvam_tools.tools, "cancel_appointment_in_db", cancel)
    monkeypatch.setattr(sarvam_tools.tools, "update_appointment_in_db", update)

    r = client.post("/api/sarvam/tools/cancel_appointment", headers=AUTH,
                    json={"caller_number": "+919876543210", "appointment_id": 5})
    assert r.status_code == 200 and r.json()["success"] is False
    assert cancel.calls[0]["caller_mobile_number"] == "+919876543210"

    r = client.post("/api/sarvam/tools/reschedule_appointment", headers=AUTH,
                    json={"caller_number": "+919876543210", "appointment_id": 5,
                          "date": "2030-01-02", "time": "11:30:00"})
    assert r.json()["success"] is True
    assert update.calls[0]["caller_mobile_number"] == "+919876543210"


def test_my_appointments_message(client, monkeypatch):
    fake = FakeTool({"success": True, "code": "SUCCESS", "payload": [
        {"appointment_id": 3, "date": "2030-01-01", "time": "10:00:00", "appointment_type": "regular", "status": "scheduled"}]})
    monkeypatch.setattr(sarvam_tools.tools, "get_upcoming_appointments", fake)
    r = client.post("/api/sarvam/tools/my_appointments", headers=AUTH, json={"caller_number": "+919876543210"})
    assert "ID 3: regular on 2030-01-01 at 10:00:00" in r.json()["message"]

    fake.result = {"success": True, "code": "NO_APPOINTMENTS", "payload": []}
    r = client.post("/api/sarvam/tools/my_appointments", headers=AUTH, json={"caller_number": "+919876543210"})
    assert r.json()["message"] == "You have no upcoming appointments."


def test_internal_errors_are_not_leaked(client, monkeypatch):
    monkeypatch.setattr(sarvam_tools.tools, "get_available_slots_for_date", FakeTool(RuntimeError("db password=hunter2")))
    r = client.post("/api/sarvam/tools/available_slots", headers=AUTH,
                    json={"caller_number": "+919876543210", "date": "2030-01-01"})
    assert r.status_code == 200
    assert r.json()["code"] == "ERROR"
    assert "hunter2" not in r.text


@pytest.mark.parametrize("endpoint,extra", [
    ("book_appointment", {"name": "Asha Rao", "appointment_type": "regular",
                          "date": "2030-01-01", "time": "10:00:00"}),
    ("my_appointments", {}),
    ("cancel_appointment", {"appointment_id": 1}),
    ("reschedule_appointment", {"appointment_id": 1, "date": "2030-01-02", "time": "11:00:00"}),
])
@pytest.mark.parametrize("bad_caller", ["{{user_identifier}}", "", "anonymous", "12345"])
def test_unusable_caller_id_is_refused_before_touching_data(client, monkeypatch, endpoint, extra, bad_caller):
    """If the platform does not fill the caller ID (e.g. an unresolved placeholder,
    a withheld number, or a web test chat), nothing is booked, listed or changed."""
    for name in ("create_appointment_in_db", "get_upcoming_appointments",
                 "cancel_appointment_in_db", "update_appointment_in_db"):
        monkeypatch.setattr(sarvam_tools.tools, name, FakeTool(AssertionError("must not be called")))

    r = client.post(f"/api/sarvam/tools/{endpoint}", headers=AUTH,
                    json={"caller_number": bad_caller, **extra})

    assert r.status_code == 200
    body = r.json()
    assert body["success"] is False
    assert body["code"] == "CALLER_ID_MISSING"
    assert body["message"]


def test_lookups_that_need_no_caller_work_without_one(client, monkeypatch):
    fake = FakeTool({"success": True, "code": "AVAILABLE_SLOTS", "payload": "Available slots: 10:00 AM"})
    monkeypatch.setattr(sarvam_tools.tools, "get_available_slots_for_date", fake)
    r = client.post("/api/sarvam/tools/available_slots", headers=AUTH, json={"date": "2030-01-01"})
    assert r.status_code == 200
    assert r.json()["success"] is True
