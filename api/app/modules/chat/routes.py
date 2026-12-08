"""
routes.py (chat) - the AI help chatbot's two addresses. Anyone may use them (no log-in needed).

  GET  /api/v1/chat/status   -> {"enabled": true/false}   (the website hides the chat button when false)
  POST /api/v1/chat          -> {"reply": "...", "removed": ["phone"]}

The website sends the new question plus the last few messages (the server keeps no chat), because
Gemini needs the earlier messages to understand "and what about my bKash?".
Limits: 30 questions an hour per computer/phone, 400 a day for the whole site (Google's free tier is small).
"""
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app.config import settings
from app.errors import AppError
from app.modules.auth.routes import client_ip
from app.modules.chat import service
from app.modules.chat.privacy import mask_private
from app.ratelimit import check_limit

router = APIRouter(prefix="/api/v1/chat", tags=["AI help chat"])


class Turn(BaseModel):
    role: Literal["user", "model"]
    text: str = Field(min_length=1, max_length=2000)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    history: list[Turn] = Field(default_factory=list, max_length=10)  # the last 10 messages at most
    lang: Literal["en", "bn"] = "en"


@router.get("/status")
def chat_status():
    return {"enabled": service.is_enabled(), "model": settings.gemini_model if service.is_enabled() else None}


@router.post("")
def chat(body: ChatIn, request: Request):
    if not body.message.strip():
        raise AppError(422, "invalid_input", "Please type a question.", {"message": "Please type a question."})
    if not service.is_enabled():
        raise AppError(503, "chat_not_configured", "The help chat is not switched on yet.")

    check_limit(f"chat:{client_ip(request)}", settings.chat_per_hour_per_ip, 3600)
    try:
        check_limit("chat:all", settings.chat_per_day_total, 24 * 3600)
    except AppError:
        raise AppError(429, "chat_busy", "The help chat has answered too many questions today. Please try again tomorrow.")

    # Private numbers are removed from EVERY user message before anything is sent to Google
    question, removed = mask_private(body.message.strip())
    turns = [{"role": t.role, "text": mask_private(t.text)[0] if t.role == "user" else t.text} for t in body.history]
    while turns and turns[0]["role"] != "user":  # Gemini wants the conversation to start with the person
        turns.pop(0)
    turns.append({"role": "user", "text": question})

    reply = service.ask_gemini(turns, body.lang)
    return {"reply": reply, "removed": removed}
