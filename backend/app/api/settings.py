"""Settings (API.md): the user's web-search mode (revoke "Always allow" by setting "ask"), their
saved preferences, and the admin's college-wide web-search switch."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from app.agent import preferences
from app.agent.runtime import get_runtime
from app.api.deps import AdminUser, DbSession, FacultyUser, SettingsDep
from app.core.errors import not_found
from app.services import web_settings

router = APIRouter(tags=["settings"])


class MySettings(BaseModel):
    web_search_mode: Literal["ask", "always"]
    web_search_enabled_globally: bool


class MySettingsIn(BaseModel):
    web_search_mode: Literal["ask", "always"]


class Preference(BaseModel):
    id: str
    text: str


class AdminSettings(BaseModel):
    web_search_enabled: bool


@router.get("/me/settings")
async def get_my_settings(user: FacultyUser, db: DbSession, settings: SettingsDep) -> MySettings:
    return MySettings(
        web_search_mode=await web_settings.get_web_mode(db, user.id),
        web_search_enabled_globally=await web_settings.web_enabled_globally(db, settings),
    )


@router.patch("/me/settings")
async def patch_my_settings(
    user: FacultyUser, body: MySettingsIn, db: DbSession, settings: SettingsDep
) -> MySettings:
    await web_settings.set_web_mode(db, user.id, body.web_search_mode)
    return await get_my_settings(user, db, settings)


@router.get("/me/preferences")
async def list_my_preferences(user: FacultyUser, request: Request) -> list[Preference]:
    runtime = await get_runtime(request.app)
    return [Preference(**p) for p in await preferences.list_prefs(runtime.store, user.id)]


@router.delete("/me/preferences/{pref_id}", status_code=204)
async def delete_my_preference(user: FacultyUser, pref_id: str, request: Request) -> Response:
    runtime = await get_runtime(request.app)
    if not await preferences.delete_pref(runtime.store, user.id, pref_id):
        raise not_found("preference")
    return Response(status_code=204)


@router.get("/admin/settings")
async def get_admin_settings(_: AdminUser, db: DbSession, settings: SettingsDep) -> AdminSettings:
    return AdminSettings(web_search_enabled=await web_settings.web_enabled_globally(db, settings))


@router.patch("/admin/settings")
async def patch_admin_settings(
    _: AdminUser, body: AdminSettings, db: DbSession, settings: SettingsDep
) -> AdminSettings:
    await web_settings.set_web_enabled_globally(db, body.web_search_enabled)
    return await get_admin_settings(_, db, settings)
