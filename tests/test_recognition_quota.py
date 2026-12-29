"""M2 cost guard: which recognition requests consume the daily Gemini quota (no DB)."""
import json
from contextlib import nullcontext
from io import BytesIO

import pytest
from PIL import Image

from backend.intake.interface import router as recognition
from backend.intake.infrastructure import quota as recognition_quota
from backend.m2.team_recognition import TeamRecognitionResult
from backend.intake.infrastructure.m2_acl import build_service


def png():
    out = BytesIO()
    Image.new("RGB", (4, 4), "white").save(out, "PNG")
    return out.getvalue()


def fake_service(billable):
    calls = []

    def service(image, consent, mode):
        calls.append(consent)
        return TeamRecognitionResult(400, {"success": False, "error": {"code": "X", "message": "x"}})

    service.billable = billable
    return service, calls


@pytest.fixture
def quota(monkeypatch):
    state = {"allowed": True, "checked": 0}

    def within(_claims):
        state["checked"] += 1
        return state["allowed"]

    monkeypatch.setattr(recognition, "authorized", lambda _claims: nullcontext())
    monkeypatch.setattr(recognition, "within_quota", within)
    return state


def run(service, consent):
    response = recognition.process(None, png(), "food", service, consent, "2026-12-24")
    return response.status_code, json.loads(response.body)


def test_quota_exceeded_blocks_before_gemini(quota):
    quota["allowed"] = False
    service, calls = fake_service(billable=True)
    status, body = run(service, True)
    assert status == 429 and body["error"]["code"] == "M2_QUOTA_EXCEEDED"
    assert calls == [] and quota["checked"] == 1


def test_no_quota_without_consent_or_provider(quota):
    quota["allowed"] = False
    for billable, consent in ((True, False), (False, True)):
        service, calls = fake_service(billable)
        run(service, consent)
        assert calls == [consent]
    assert quota["checked"] == 0


def test_billable_only_when_key_and_model_configured(monkeypatch):
    monkeypatch.setenv("M2_GEMINI_MODEL", "gemini-3.1-flash-lite")
    assert build_service(api_key="k").billable is True
    assert build_service(api_key="").billable is False
    assert build_service(api_key="k", model="").billable is False


@pytest.mark.parametrize("raw,expected", [("", 20), ("5", 5), ("0", 20), ("-3", 20), ("abc", 20)])
def test_limit_parsing(monkeypatch, raw, expected):
    monkeypatch.setenv("M2_DAILY_USER_LIMIT", raw)
    assert recognition_quota.limit("M2_DAILY_USER_LIMIT", 20) == expected
