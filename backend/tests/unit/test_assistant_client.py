"""The Gemini client (D-144) against a mock transport: what it sends, and how each failure reads."""

import json

import httpx
import pytest

from app.assistant import client as client_module
from app.assistant.client import AssistantError, GeminiClient
from app.models import Speaker


@pytest.fixture(autouse=True)
def no_pause(monkeypatch):
    monkeypatch.setattr(client_module, "RETRY_PAUSE_SECONDS", 0)


TURNS = [(Speaker.CLINICIAN, "Data and first question"), (Speaker.ASSISTANT, "First answer"),
         (Speaker.CLINICIAN, "Follow-up")]


def _client(handler) -> GeminiClient:
    return GeminiClient("test-key-123", "gemini-test-flash", 5, transport=httpx.MockTransport(handler))


def _ok(parts, **extra):
    return httpx.Response(200, json={"candidates": [{"content": {"parts": parts}, "finishReason": "STOP", **extra}]})


def test_the_request_carries_the_conversation_and_keeps_the_key_out_of_the_address():
    seen = {}

    def handler(request: httpx.Request):
        seen["url"], seen["key"], seen["body"] = str(request.url), request.headers["x-goog-api-key"], json.loads(request.content)
        return _ok([{"text": "An answer."}])

    assert _client(handler).reply("Rules", TURNS) == "An answer."
    assert seen["url"] == "https://generativelanguage.googleapis.com/v1beta/models/gemini-test-flash:generateContent"
    assert "test-key-123" not in seen["url"] and seen["key"] == "test-key-123"
    assert seen["body"]["systemInstruction"] == {"parts": [{"text": "Rules"}]}
    assert [(c["role"], c["parts"][0]["text"]) for c in seen["body"]["contents"]] == [
        ("user", "Data and first question"), ("model", "First answer"), ("user", "Follow-up")]


def test_reasoning_parts_are_left_out_of_the_answer():
    client = _client(lambda r: _ok([{"text": "thinking...", "thought": True}, {"text": "The answer."}]))

    assert client.reply("Rules", TURNS) == "The answer."


@pytest.mark.parametrize(("status", "message"), [
    (401, "refused the key"), (403, "refused the key"), (404, "no model called 'gemini-test-flash'"),
    (429, "free limit"), (500, "having a problem"), (503, "busy on Google's side"), (400, "HTTP 400"),
])
def test_each_refusal_says_what_to_do(status, message):
    client = _client(lambda r: httpx.Response(status, json={"error": {"message": "secret detail"}}))

    with pytest.raises(AssistantError, match=message):
        client.reply("Rules", TURNS)


@pytest.mark.parametrize("data", [
    {"promptFeedback": {"blockReason": "SAFETY"}},  # nothing came back
    {"candidates": [{"content": {"parts": []}, "finishReason": "MAX_TOKENS"}]},  # an empty answer
    {"candidates": [{"content": {"parts": [{"text": "  "}]}, "finishReason": "STOP"}]},
])
def test_no_answer_is_an_error_not_an_empty_message(data):
    client = _client(lambda r: httpx.Response(200, json=data))

    with pytest.raises(AssistantError, match="gave no answer"):
        client.reply("Rules", TURNS)


def test_a_timeout_and_a_lost_connection_are_explained():
    def timeout(request):
        raise httpx.ReadTimeout("slow", request=request)

    def offline(request):
        raise httpx.ConnectError("no route", request=request)

    with pytest.raises(AssistantError, match="too long"):
        _client(timeout).reply("Rules", TURNS)
    with pytest.raises(AssistantError, match="could not be reached"):
        _client(offline).reply("Rules", TURNS)


def test_a_server_error_or_dropped_connection_is_tried_once_more():
    answers = iter([httpx.Response(503), _ok([{"text": "Second time lucky."}])])
    calls = []

    def flaky(request):
        calls.append(1)
        return next(answers)

    def dropped_then_ok(request):
        calls.append(1)
        if len(calls) == 3:
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.", request=request)
        return _ok([{"text": "Back again."}])

    assert _client(flaky).reply("Rules", TURNS) == "Second time lucky."
    assert _client(dropped_then_ok).reply("Rules", TURNS) == "Back again."
    assert len(calls) == 4


def test_a_second_failure_is_reported_and_a_refusal_is_not_retried():
    calls = []

    def always(status):
        def handler(request):
            calls.append(status)
            return httpx.Response(status)
        return handler

    with pytest.raises(AssistantError, match="having a problem"):
        _client(always(500)).reply("Rules", TURNS)
    with pytest.raises(AssistantError, match="free limit"):
        _client(always(429)).reply("Rules", TURNS)
    assert calls == [500, 500, 429]


def test_the_daily_limit_is_told_apart_from_the_per_minute_one():
    # D-146: the free tier allows 20 requests a day for some models; waiting a minute won't help.
    daily = {"error": {"code": 429, "message": "Quota exceeded for metric: generate_content_free_tier_requests, "
                                                "limit: 20 ... Generate content requests per day limit exceeded on Free Tier."}}
    client = _client(lambda r: httpx.Response(429, json=daily))

    with pytest.raises(AssistantError, match="free daily limit"):
        client.reply("Rules", TURNS)
