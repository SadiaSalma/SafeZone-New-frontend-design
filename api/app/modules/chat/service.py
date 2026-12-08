"""
service.py (chat) - sends one question (plus the last few messages) to Google Gemini and returns the answer.

Nothing is saved: no chat is written to the database or to the log. Only the rate-limit counters are kept.
Gemini's REST address (no extra library needed, httpx is already installed):
    POST https://generativelanguage.googleapis.com/v1beta/models/<model>:generateContent
    header x-goog-api-key: <key from .env>
"""
import logging

import httpx

from app.config import settings
from app.errors import AppError
from app.modules.chat.prompt import LANGUAGE_HINT, SYSTEM_PROMPT

log = logging.getLogger("safezone.chat")
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def is_enabled() -> bool:
    return bool(settings.gemini_api_key.strip())


def ask_gemini(history: list[dict], lang: str) -> str:
    """history = [{"role": "user"|"model", "text": "..."}, ...], the last one is the new question."""
    if not is_enabled():
        raise AppError(503, "chat_not_configured", "The help chat is not switched on yet.")

    body = {
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT + "\n\n" + LANGUAGE_HINT.get(lang, "")}]},
        "contents": [{"role": m["role"], "parts": [{"text": m["text"]}]} for m in history],
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 800},
    }
    try:
        response = httpx.post(
            GEMINI_URL.format(model=settings.gemini_model),
            headers={"x-goog-api-key": settings.gemini_api_key.strip()},
            json=body,
            timeout=settings.gemini_timeout_seconds,
        )
    except httpx.HTTPError as e:
        log.warning("Gemini not reachable: %s", type(e).__name__)
        raise AppError(502, "chat_failed", "The help chat could not be reached. Please try again.")

    if response.status_code == 429:  # Google's free-tier limit for the minute or the day
        raise AppError(503, "chat_busy", "The help chat is busy right now. Please try again in a few minutes.")
    if response.status_code != 200:
        # Only the status and Google's short reason go to the log, never the question
        reason = (response.json().get("error", {}).get("status") if "json" in response.headers.get("content-type", "") else "")
        log.warning("Gemini answered %s %s", response.status_code, reason)
        raise AppError(502, "chat_failed", "The help chat could not answer. Please try again.")

    data = response.json()
    candidates = data.get("candidates") or []
    parts = (candidates[0].get("content") or {}).get("parts", []) if candidates else []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    if not text:  # blocked by Google's safety filter, or empty
        raise AppError(422, "chat_no_answer", "The help chat can't answer that. Try asking in a different way.")
    return text
