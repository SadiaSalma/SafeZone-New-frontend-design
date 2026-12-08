"""
routes.py (news) - "From the news" (Dhaka thefts reported by newspapers, NOT verified by SafeZone).

  GET  /api/v1/public/news?area=<thana code>&days=30   newest stories, all of Dhaka or one thana (anyone)
  GET  /api/v1/admin/news?page=1                        every saved story + the last run (admin)
  POST /api/v1/admin/news/refresh                       read the feeds now (admin; normally every hour)
  PUT  /api/v1/admin/news/{id}                          hide or show a wrongly matched story (admin)
"""
from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel

from app.deps import require_roles
from app.errors import AppError
from app.modules.news import service

public = APIRouter(prefix="/api/v1/public", tags=["Public"])
admin = APIRouter(prefix="/api/v1/admin/news", tags=["News (admin)"])
admins = require_roles("admin")


class HideIn(BaseModel):
    hidden: bool


@public.get("/news", summary="Dhaka thefts from the news (not verified by SafeZone)")
def public_news(response: Response, area: str | None = Query(None, max_length=40), days: int = 30):
    if days not in (7, 30, 90):
        raise AppError(422, "invalid_input", "Choose 7, 30 or 90 days.", {"days": "Choose 7, 30 or 90 days."})
    response.headers["Cache-Control"] = "public, max-age=300"
    return {"items": service.public_news(area, days)}


@admin.get("", summary="Every saved news story")
def admin_news(page: int = Query(1, ge=1, le=10_000), user: dict = Depends(admins)):
    return service.admin_news(page)


@admin.post("/refresh", summary="Read the news feeds now")
def refresh(user: dict = Depends(admins)):
    return service.collect()


@admin.put("/{item_id}", summary="Hide or show a story")
def hide(item_id: str, data: HideIn, user: dict = Depends(admins)):
    return service.set_hidden(user, item_id, data.hidden)
