"""Calling the AI service (D-144): Google's Gemini API, over plain HTTPS with httpx.

Only this module talks to the service. The key travels in a request header, never in the address,
so it can't end up in a log of addresses. Tests use a fake client with the same `reply` method, or
this one with a mock transport."""

import time
from collections.abc import Sequence
from typing import Any, Protocol

import httpx

from app.models import Speaker

API = "https://generativelanguage.googleapis.com/v1beta"
MAX_OUTPUT_TOKENS = 4096
# The free service now and then answers with a server error or drops the connection, and the same
# request works a moment later, so such a failure is tried once more. A timeout is not: it has
# already made the user wait.
ATTEMPTS = 2
RETRY_PAUSE_SECONDS = 2.0


class AssistantError(Exception):
    """The service gave no answer. The message is safe to show the user."""


class AssistantClient(Protocol):
    model: str

    def reply(self, system: str, turns: Sequence[tuple[Speaker, str]]) -> str: ...


class GeminiClient:
    def __init__(self, api_key: str, model: str, timeout_seconds: int,
                 transport: httpx.BaseTransport | None = None):
        self.model = model
        self._key = api_key
        self._timeout = timeout_seconds
        self._transport = transport  # a test passes a mock transport; None sends for real

    def reply(self, system: str, turns: Sequence[tuple[Speaker, str]]) -> str:
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user" if speaker is Speaker.CLINICIAN else "model", "parts": [{"text": text}]}
                         for speaker, text in turns],
            "generationConfig": {"maxOutputTokens": MAX_OUTPUT_TOKENS},
        }
        for attempt in range(1, ATTEMPTS + 1):
            last = attempt == ATTEMPTS
            try:
                with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                    response = client.post(f"{API}/models/{self.model}:generateContent", json=body,
                                           headers={"x-goog-api-key": self._key})
            except httpx.TimeoutException:
                raise AssistantError("The AI service took too long to answer. Try again.") from None
            except httpx.HTTPError:
                if last:
                    raise AssistantError("The AI service could not be reached. Check the internet connection.") from None
                time.sleep(RETRY_PAUSE_SECONDS)
                continue
            if response.status_code >= 500 and not last:
                time.sleep(RETRY_PAUSE_SECONDS)
                continue
            break
        if response.status_code != 200:
            raise AssistantError(status_message(response.status_code, self.model, response.text))
        try:
            data = response.json()
        except ValueError:
            raise AssistantError("The AI service sent an answer that could not be read.") from None
        return answer_text(data)


DAILY_LIMIT = "The AI service's free daily limit for this model has been used up. It resets at midnight Pacific time: 09:00 Lagos time from November to March, 08:00 from March to November."


def status_message(status: int, model: str, body: str = "") -> str:
    if status in (401, 403):
        return "The AI service refused the key. Check GEMINI_API_KEY in .env."
    if status == 404:
        return f"The AI service has no model called '{model}'. Check GEMINI_MODEL in .env."
    if status == 429:
        # The free tier has a limit per minute and one per day (20 requests a day for some models);
        # Google's message says which. The daily count resets at midnight Pacific time, which moves with
        # US summer time: on 12 Nov 2026 calls failed at 08:10 Lagos and worked at 09:05 (D-146).
        if "per day" in body.lower():
            return DAILY_LIMIT
        return "The AI service's free limit has been reached for now. Try again in a minute."
    if status == 503:  # Google's free models are often "experiencing high demand"
        return "The AI model is busy on Google's side (high demand). Try again in a few minutes."
    if status >= 500:
        return "The AI service is having a problem. Try again shortly."
    return f"The AI service refused the request (HTTP {status})."


def answer_text(data: Any) -> str:
    candidates = data.get("candidates") if isinstance(data, dict) else None
    if not candidates:
        reason = ((data or {}).get("promptFeedback") or {}).get("blockReason", "no reason given") \
            if isinstance(data, dict) else "no reason given"
        raise AssistantError(f"The AI service gave no answer ({reason}).")
    parts = (candidates[0].get("content") or {}).get("parts") or []
    # A thinking model may return its reasoning as parts marked "thought"; only the answer is kept.
    text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    if not text:
        reason = candidates[0].get("finishReason", "no reason given")
        raise AssistantError(f"The AI service gave no answer ({reason}).")
    return text
