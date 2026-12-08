"""
main.py - the starting point of the SafeZone backend.

The server program (uvicorn) loads the `app` object from this file:
    uvicorn app.main:app --reload --port 8000
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse

from app.config import settings
from app.db import database_status
from app.errors import register_error_handlers
from app.jobs import alert_worker, news_worker
from app.modules.alerts.routes import router as alerts_router
from app.modules.areas.routes import router as areas_router
from app.modules.auth.routes import router as auth_router
from app.modules.chat.routes import router as chat_router
from app.modules.crime_mix.routes import router as crime_mix_router
from app.modules.admin.routes import router as admin_router
from app.modules.crime.public_routes import router as crime_public_router
from app.modules.crime.routes import router as crime_admin_router
from app.modules.ocr.routes import router as ocr_router
from app.modules.news.routes import admin as news_admin, public as news_public
from app.modules.public.routes import router as public_router
from app.modules.push.routes import router as push_router
from app.modules.reports.routes import router as reports_router
from app.modules.review.routes import router as review_router
from app.modules.simulator.routes import router as simulator_router
from app.modules.users.routes import router as users_router
from app.security import csrf_header_check

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Runs when the server starts (before `yield`) and when it stops (after)."""
    if settings.background_jobs:
        alert_worker.start()  # Task 22: sends approved alerts
        if settings.news_feeds:
            news_worker.start()  # "From the news": reads the newspapers' RSS feeds once an hour
    yield
    alert_worker.stop()
    news_worker.stop()


# Create the web application. The title and version appear on the /docs page.
# docs_url=None: we serve our own /docs page (see the bottom of this file).
app = FastAPI(title=settings.app_name, version="0.17.0", docs_url=None, lifespan=lifespan)

# Every error comes back in the same shape: {"error": {"code", "message", "fields"}}
register_error_handlers(app)

# Requests that change data must carry the X-SafeZone: 1 header (CSRF protection).
app.middleware("http")(csrf_header_check)

# CORS: only our own website may call this backend from a browser, never "*".
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.web_origin],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "X-SafeZone"],
)

# Feature modules: each adds its own web addresses
app.include_router(auth_router)  # /api/v1/auth/... (sign up, codes, log in)
app.include_router(chat_router)  # /api/v1/chat (AI help chatbot, Google Gemini)
app.include_router(crime_mix_router)  # /api/v1/public/crime-mix (crime-type model trained in Colab)
app.include_router(news_public)  # /api/v1/public/news ("From the news")
app.include_router(news_admin)  # /api/v1/admin/news
app.include_router(users_router)  # /api/v1/me
app.include_router(areas_router)  # /api/v1/areas, /api/v1/police-stations (Task 12)
app.include_router(reports_router)  # /api/v1/reports, /api/v1/me/reports (Task 14)
app.include_router(review_router)  # /api/v1/review (Task 18, verifiers)
app.include_router(simulator_router)  # /api/v1/admin/simulator (Task 21)
app.include_router(alerts_router)  # /api/v1/admin/alerts (Task 22)
app.include_router(push_router)  # /api/v1/push (Task 23)
app.include_router(public_router)  # /api/v1/public (Task 25, no log-in)
app.include_router(crime_admin_router)  # /api/v1/admin/crime-* (Task 27)
app.include_router(crime_public_router)  # /api/v1/public/crime (Task 28)
app.include_router(ocr_router)  # /api/v1/gd-scans (Task 29: reading GD photos)
app.include_router(admin_router)  # /api/v1/admin/stats, staff, areas, stations, gd-formats, settings, audit-logs (Task 30)


@app.get("/api/v1/health")
def health():
    """Answer 'I am alive' and say whether the database is reachable.

    The website's status light calls this every 30 seconds.
    status is "ok" when everything works, "degraded" when the database is down.
    """
    database = database_status()
    return {
        "status": "ok" if database["ok"] else "degraded",
        "app": settings.app_name,
        "env": settings.app_env,
        "version": app.version,
        "database": database,
    }


@app.get("/docs", include_in_schema=False)
def docs_page():
    """The interactive docs page, where you can click "Try it out" on every address.

    Our own website always adds the X-SafeZone: 1 safety header to changes
    (web/lib/api.ts). This page does the same, so "Try it out" works for
    sign up, log in, etc. Security is unchanged: a bad website still cannot
    add this header to requests.
    """
    page = get_swagger_ui_html(openapi_url=app.openapi_url, title=f"{settings.app_name} - docs").body.decode()
    page = page.replace(
        "SwaggerUIBundle({",
        "SwaggerUIBundle({\n        requestInterceptor: (req) => { req.headers['X-SafeZone'] = '1'; return req; },",
        1,
    )
    return HTMLResponse(page)
