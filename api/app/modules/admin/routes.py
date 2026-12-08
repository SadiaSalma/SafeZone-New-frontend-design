"""
routes.py (admin) - Task 30: the admin panel's addresses.

  GET  /api/v1/admin/stats                    overview numbers
  GET  /api/v1/admin/staff                    all verifiers and admins
  POST /api/v1/admin/staff                    add a verifier or admin
  PUT  /api/v1/admin/staff/{id}               suspend / reactivate / change role
  GET  /api/v1/admin/areas?type=thana         thanas or wards
  PUT  /api/v1/admin/areas/{code}             names, alert radius, on/off
  GET  /api/v1/admin/stations                 police stations
  PUT  /api/v1/admin/stations/{code}          name, phone, on/off
  GET  /api/v1/admin/gd-formats               GD number formats
  POST /api/v1/admin/gd-formats               add a format (the example must match)
  PUT  /api/v1/admin/gd-formats/{id}          switch a format on or off
  GET  /api/v1/admin/settings/risk            risk points and levels
  PUT  /api/v1/admin/settings/risk            save them
  GET  /api/v1/admin/audit-logs?page=1        the audit log, newest first, 50 per page

  Users (every account):
  GET    /api/v1/admin/users?role=&status=&q=&page=   search accounts by name or phone
  POST   /api/v1/admin/users/{id}/ban                 block an account (reason required)
  POST   /api/v1/admin/users/{id}/unban               let it log in again
  DELETE /api/v1/admin/staff/{id}                     remove a verifier or admin for good
  GET    /api/v1/admin/verifier-performance?days=30   decisions, speed and "approved but later removed as fake" per person

  Reports (every report):
  GET    /api/v1/admin/reports?status=&theft_type=&q=&page=
  POST   /api/v1/admin/reports                        add a verified report (optionally warn people nearby)
  PUT    /api/v1/admin/reports/{id}                   fix its type, time or texts
  POST   /api/v1/admin/reports/{id}/remove            take a fake report down (optionally ban the reporter)
  DELETE /api/v1/admin/reports/{id}                   delete it and everything attached, for good
  POST   /api/v1/admin/reports/bulk                   remove as fake / delete many at once (up to 100)
"""
from datetime import date, datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, ValidationInfo, field_validator

from app.deps import require_roles
from app.errors import AppError
from app.modules.admin import people, performance, profile, reports, service
from app.modules.reports.schemas import DHAKA, TheftType, clean_gd_number
from app.schema import REPORT_STATUSES

router = APIRouter(prefix="/api/v1/admin", tags=["Admin panel"])
admins = require_roles("admin")


class StaffIn(BaseModel):
    name_en: str
    phone: str
    password: str
    role: Literal["verifier", "admin"]


class StaffChange(BaseModel):
    status: Literal["active", "suspended"] | None = None
    role: Literal["verifier", "admin"] | None = None


class AreaChange(BaseModel):
    name_en: str | None = Field(default=None, min_length=2, max_length=60)
    name_bn: str | None = Field(default=None, max_length=60)
    alert_radius_m: int | None = Field(default=None, ge=300, le=3000)  # FR-17: 1 km by default
    is_active: bool | None = None


class StationChange(BaseModel):
    name_en: str | None = Field(default=None, min_length=2, max_length=80)
    name_bn: str | None = Field(default=None, max_length=80)
    phone: str | None = Field(default=None, pattern=r"^[0-9+\- ]{0,20}$")
    is_active: bool | None = None


class GdFormatIn(BaseModel):
    regex: str = Field(min_length=2, max_length=120)
    example: str = Field(min_length=1, max_length=40)
    label: str = Field(default="", max_length=80)


class GdFormatChange(BaseModel):
    is_active: bool


class RiskPoints(BaseModel):
    gd_format: int = Field(ge=0, le=100)
    gd_timing: int = Field(ge=0, le=100)
    place_in_gd_thana: int = Field(ge=0, le=100)
    nearby_duplicate: int = Field(ge=0, le=100)
    history: int = Field(ge=0, le=50)
    gd_copy: int = Field(ge=0, le=100)
    ocr_mismatch: int = Field(default=15, ge=0, le=100)  # Task 29


class RiskLevels(BaseModel):
    medium_from: int = Field(ge=1, le=99)
    high_from: int = Field(ge=2, le=100)


class RiskIn(BaseModel):
    risk_points: RiskPoints
    risk_levels: RiskLevels


@router.get("/stats")
def stats(user: dict = Depends(admins)):
    return service.stats()


@router.get("/staff")
def list_staff(user: dict = Depends(admins)):
    return {"staff": service.list_staff()}


@router.post("/staff", status_code=201)
def add_staff(data: StaffIn, user: dict = Depends(admins)):
    return service.add_staff(user, data.name_en, data.phone, data.password, data.role)


@router.put("/staff/{user_id}")
def change_staff(user_id: str, data: StaffChange, user: dict = Depends(admins)):
    return service.change_staff(user, user_id, data.status, data.role)


@router.get("/areas")
def list_areas(type: Literal["thana", "ward"] = "thana", user: dict = Depends(admins)):
    return {"areas": service.list_areas(type)}


@router.put("/areas/{code}")
def change_area(code: str, data: AreaChange, user: dict = Depends(admins)):
    return service.change_area(user, code, data.model_dump())


@router.get("/stations")
def list_stations(user: dict = Depends(admins)):
    return {"stations": service.list_stations()}


@router.put("/stations/{code}")
def change_station(code: str, data: StationChange, user: dict = Depends(admins)):
    return service.change_station(user, code, data.model_dump())


@router.get("/gd-formats")
def list_gd_formats(user: dict = Depends(admins)):
    return {"formats": service.list_gd_formats()}


@router.post("/gd-formats", status_code=201)
def add_gd_format(data: GdFormatIn, user: dict = Depends(admins)):
    return service.add_gd_format(user, data.regex, data.example, data.label)


@router.put("/gd-formats/{format_id}")
def change_gd_format(format_id: str, data: GdFormatChange, user: dict = Depends(admins)):
    return service.change_gd_format(user, format_id, data.is_active)


@router.get("/settings/risk")
def risk_settings(user: dict = Depends(admins)):
    return service.risk_settings()


@router.put("/settings/risk")
def save_risk_settings(data: RiskIn, user: dict = Depends(admins)):
    return service.save_risk_settings(user, data.risk_points.model_dump(), data.risk_levels.model_dump())


@router.get("/audit-logs")
def audit_logs(page: int = Query(1, ge=1, le=10_000), action: str | None = Query(None, max_length=40),
               entity: str | None = Query(None, max_length=40), user: dict = Depends(admins)):
    return service.audit_log(page, action, entity)


# ---------------------------------------------------------------- users
class BanIn(BaseModel):
    reason: str = Field(min_length=5, max_length=300, examples=["Sent three fake reports in one day."])
    remove_waiting_reports: bool = False  # also take down their reports that are still waiting for review


@router.get("/users")
def list_users(role: Literal["victim", "verifier", "admin"] | None = None,
               status: Literal["active", "suspended", "pending_verify"] | None = None,
               q: str = Query("", max_length=60), page: int = Query(1, ge=1, le=10_000), user: dict = Depends(admins)):
    return people.list_users(role, status, q, page)


@router.post("/users/{user_id}/ban")
def ban_user(user_id: str, data: BanIn, user: dict = Depends(admins)):
    return people.ban(user, user_id, data.reason, data.remove_waiting_reports)


@router.post("/users/{user_id}/unban")
def unban_user(user_id: str, user: dict = Depends(admins)):
    return people.unban(user, user_id)


@router.get("/users/{user_id}/profile", summary="One person: details, NID (last 4), every report with its GD, messages")
def user_profile(user_id: str, user: dict = Depends(admins)):
    return profile.profile(user_id)


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=profile.MESSAGE_MAX)
    sms: bool = False  # also send it as an SMS (only to a confirmed number)


@router.post("/users/{user_id}/messages", status_code=201, summary="Send this person a message (inbox + notification, SMS optional)")
def message_user(user_id: str, data: MessageIn, user: dict = Depends(admins)):
    return profile.send_message(user, user_id, data.text, data.sms)


@router.get("/verifier-performance")
def verifier_performance(days: int = Query(30, ge=1, le=365), user: dict = Depends(admins)):
    if days not in (7, 30, 90):
        raise AppError(422, "invalid_input", "Some fields are not valid.", {"days": "Choose 7, 30 or 90 days."})
    return performance.verifier_performance(days)


@router.delete("/staff/{user_id}")
def remove_staff(user_id: str, user: dict = Depends(admins)):
    return people.remove_staff(user, user_id)


# ---------------------------------------------------------------- reports
def _utc(value: datetime) -> datetime:
    """A time without a zone is Dhaka time (like the victim's form); everything is stored in UTC."""
    return (value.replace(tzinfo=DHAKA) if value.tzinfo is None else value).astimezone(timezone.utc)


class AdminGdIn(BaseModel):
    type: Literal["GD", "FIR"] = "GD"
    number: str
    date: date
    police_station: str = Field(min_length=1, max_length=60)

    @field_validator("number")
    @classmethod
    def check_number(cls, value: str) -> str:
        return clean_gd_number(value)


class AdminReportIn(BaseModel):
    theft_type: TheftType
    occurred_at: datetime
    lat: float = Field(ge=20.5, le=26.7)
    lng: float = Field(ge=88.0, le=92.7)
    landmark: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=1000)
    stolen_items: str = Field(default="", max_length=300)
    gd: AdminGdIn | None = None  # optional for an admin
    send_alert: bool = False  # "warn people nearby"

    @field_validator("occurred_at")
    @classmethod
    def as_utc(cls, value: datetime) -> datetime:
        return _utc(value)


class AdminReportChange(BaseModel):
    theft_type: TheftType | None = None
    occurred_at: datetime | None = None
    landmark: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    stolen_items: str | None = Field(default=None, max_length=300)

    @field_validator("occurred_at")
    @classmethod
    def as_utc(cls, value: datetime | None) -> datetime | None:
        return None if value is None else _utc(value)


class RemoveIn(BaseModel):
    reason: str = Field(min_length=5, max_length=300, examples=["The GD number does not exist at Ramna PS."])
    ban_reporter: bool = False


class BulkIn(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=100)
    action: Literal["remove", "delete"]
    reason: str = Field(default="", max_length=300, validate_default=True)  # required for "remove"
    ban_reporters: bool = False

    @field_validator("reason")
    @classmethod
    def remove_needs_reason(cls, value: str, info: ValidationInfo) -> str:
        if info.data.get("action") == "remove" and len(value.strip()) < 5:
            raise ValueError("Write why these reports are fake (at least 5 characters).")
        return value


@router.post("/reports/bulk")
def bulk_reports(data: BulkIn, user: dict = Depends(admins)):
    return reports.bulk(user, data.ids, data.action, data.reason, data.ban_reporters)


@router.get("/reports")
def list_reports(status: Literal[REPORT_STATUSES] | None = None, theft_type: TheftType | None = None,
                 q: str = Query("", max_length=60), page: int = Query(1, ge=1, le=10_000), user: dict = Depends(admins)):
    return reports.list_reports(status, theft_type, q, page)


@router.post("/reports", status_code=201)
def add_report(data: AdminReportIn, user: dict = Depends(admins)):
    return reports.add_report(user, data.model_dump())


@router.put("/reports/{report_id}")
def edit_report(report_id: str, data: AdminReportChange, user: dict = Depends(admins)):
    return reports.edit_report(user, report_id, data.model_dump())


class SendAlertIn(BaseModel):
    text_en: str | None = Field(default=None, max_length=500)  # None = the text saved at approval
    text_bn: str | None = Field(default=None, max_length=500)


@router.get("/reports/{report_id}/send-alert", summary="The alert message Send alert would send (to check or edit first)")
def alert_draft(report_id: str, user: dict = Depends(admins)):
    return reports.alert_draft(report_id)


@router.get("/reports/{report_id}/alert", summary="The report's alert: status and how far it reached")
def alert_result(report_id: str, user: dict = Depends(admins)):
    return reports.alert_result(report_id)


@router.post("/reports/{report_id}/send-alert")
def send_alert(report_id: str, data: SendAlertIn, user: dict = Depends(admins)):
    return reports.send_alert(user, report_id, data.text_en, data.text_bn)


@router.post("/reports/{report_id}/remove")
def remove_report(report_id: str, data: RemoveIn, user: dict = Depends(admins)):
    return reports.remove_fake(user, report_id, data.reason, data.ban_reporter)


@router.delete("/reports/{report_id}")
def delete_report(report_id: str, user: dict = Depends(admins)):
    return reports.delete_report(user, report_id)
