"""Routes for projects, their members, registration by invitation, and the administrator's view of both."""
from __future__ import annotations

import os
from pathlib import Path
import re
import tempfile
from typing import Any, Literal

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from terramind import accounts, event_store, lifecycle, projects

from . import auth
from .errors import ApiError
from .platform import Login, _guard, _signed_in

router = APIRouter(prefix="/api")
Role = Literal["owner", "editor", "viewer"]


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=500)


class ProjectPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=500)


class Member(BaseModel):
    username: str = Field(min_length=1, max_length=60)
    role: Role = "viewer"


def _try(fn, *a, **k):
    try:
        return fn(*a, **k)
    except projects.ProjectError as exc:
        raise ApiError(400, "invalid_input", str(exc), message=str(exc))


def _mine(request: Request, pid: str, *, owner: bool = False) -> dict:
    """The project, if the caller is a member. Somebody else's project answers exactly like one that does not exist."""
    p = projects.access(auth.current(request), pid)
    if p is None:
        raise ApiError(404, "not_found", pid, message="This project does not exist, or you are not a member of it.")
    if owner and (not p["private"] or p["role"] != "owner"):
        raise ApiError(403, "forbidden", message="Only an owner of the project can do this." if p["private"] else "The shared workspace is managed through user roles.")
    return p


@router.get("/projects", tags=["projects"])
def my_projects(request: Request) -> dict[str, Any]:
    p = request.state.project
    return {"active": p["project_id"] if p else None, "items": projects.list_for(auth.current(request))}


@router.post("/projects", status_code=201, tags=["projects"])
def create_project(body: ProjectIn, request: Request) -> dict[str, Any]:
    """A new private project. Only its members can see its areas, events, analyses and reports."""
    u = auth.current(request)
    p = _try(projects.create, body.name, u, body.description)
    accounts.audit(u["username"], "project_created", p["project_id"])
    return p


@router.post("/projects/{pid}/select", tags=["projects"])
def select_project(pid: str, request: Request) -> dict[str, Any]:
    """Every following request of this sign-in works in this project. Scripts can send the header X-GeoPulse-Project instead."""
    p = _mine(request, pid)
    auth.choose_project(request, pid)
    return p


@router.get("/projects/{pid}", tags=["projects"])
def get_project(pid: str, request: Request) -> dict[str, Any]:
    p = _mine(request, pid)
    return p | {"members": projects.members(pid) if p["private"] else []}


@router.patch("/projects/{pid}", tags=["projects"])
def patch_project(pid: str, body: ProjectPatch, request: Request) -> dict[str, Any]:
    _mine(request, pid, owner=True)
    _try(projects.update, pid, **body.model_dump(exclude_none=True))
    accounts.audit(auth.current(request)["username"], "project_changed", pid)
    return get_project(pid, request)


@router.get("/projects-closed", tags=["projects"])
def closed_projects(request: Request) -> dict[str, Any]:
    """Archived projects, and projects in the trash, that you own."""
    return {"keep_days": lifecycle.KEEP_DAYS, "items": lifecycle.closed(auth.current(request))}


@router.post("/projects/{pid}/archive", tags=["projects"])
def archive_project(pid: str, request: Request) -> dict[str, Any]:
    """Closes the project: nobody can open it and its checks stop. Nothing is removed, and an owner can restore it at any time."""
    _mine(request, pid, owner=True)
    projects.archive(pid)
    accounts.audit(auth.current(request)["username"], "project_archived", pid)
    return {"archived": True}


@router.delete("/projects/{pid}", tags=["projects"])
def delete_project(pid: str, request: Request) -> dict[str, Any]:
    """Moves the project to the trash. An owner can restore it until the day in the answer; after that the worker removes it with all its files."""
    u = auth.current(request)
    if not lifecycle.owned_closed(u, pid):
        _mine(request, pid, owner=True)
    day = lifecycle.delete(pid, u["username"])
    accounts.audit(u["username"], "project_deleted", pid, removed_on=day)
    return {"deleted": True, "gone_on": day}


def _closed(request: Request, pid: str) -> dict:
    p = lifecycle.owned_closed(auth.current(request), pid)
    if p is None:
        raise ApiError(404, "not_found", pid, message="This project is not archived or in the trash, or you do not own it.")
    return p


@router.post("/projects/{pid}/restore", tags=["projects"])
def restore_project(pid: str, request: Request) -> dict[str, Any]:
    """Brings an archived or deleted project back with everything in it."""
    _closed(request, pid)
    _try(lifecycle.restore, pid)
    accounts.audit(auth.current(request)["username"], "project_restored", pid)
    return projects.access(auth.current(request), pid)


class Confirm(BaseModel):
    name: str = Field(max_length=80)


@router.post("/projects/{pid}/remove", tags=["projects"])
def remove_project(pid: str, body: Confirm, request: Request) -> dict[str, Any]:
    """Removes a project in the trash now. It cannot be brought back, so its exact name must be sent."""
    p = _closed(request, pid)
    if body.name.strip() != p["name"]:
        raise ApiError(400, "invalid_input", "name", message="The name does not match. Nothing was removed.")
    _try(lifecycle.remove, pid)
    accounts.audit(auth.current(request)["username"], "project_removed", pid)
    return {"removed": True}


@router.get("/projects/{pid}/usage", tags=["projects"])
def project_usage(pid: str, request: Request) -> dict[str, Any]:
    """Space used, by kind of result and by person."""
    _mine(request, pid)
    return lifecycle.usage(pid)


@router.get("/projects/{pid}/areas", tags=["projects"])
def project_areas(pid: str, request: Request) -> list[dict]:
    """The areas of a project with the number of their analyses and changes, to choose one for a copy or a move."""
    _mine(request, pid)
    return lifecycle.areas(pid)


@router.post("/projects/{pid}/export", tags=["projects"])
def export_project(pid: str, request: Request, files: bool = Query(True, description="Also the pictures, maps and reports of every analysis")) -> FileResponse:
    """Everything the project stores as one ZIP file with open formats (JSON lines, GeoJSON, GeoTIFF, PNG, HTML)."""
    p, u = _mine(request, pid), auth.current(request)["username"]
    if p["role"] == "viewer":
        raise ApiError(403, "forbidden", message="An owner or editor of the project can export it.")
    fd, name = tempfile.mkstemp(suffix=".zip", dir=event_store.DB_PATH.parent, prefix=".export_")
    os.close(fd)
    try:
        lifecycle.export(pid, Path(name), files=files)
    except BaseException:
        os.unlink(name)
        raise
    accounts.audit(u, "project_exported", pid, files=files)
    title = re.sub(r"[^A-Za-z0-9]+", "-", p["name"]).strip("-") or "project"
    return FileResponse(name, media_type="application/zip", filename=f"GeoPulse-{title}.zip", background=BackgroundTask(os.unlink, name))


class Transfer(BaseModel):
    to: str = Field(max_length=40)
    move: bool = False


@router.post("/projects/{pid}/areas/{roi_id}/transfer", tags=["projects"])
def transfer_area(pid: str, roi_id: str, body: Transfer, request: Request) -> dict[str, Any]:
    """Copies or moves an area with its analyses, changes, history, reports and files to another project. Editors may copy; moving needs an owner here."""
    a, b = _mine(request, pid), _mine(request, body.to)
    if not (a["can_edit"] and b["can_edit"]) or (body.move and a["role"] != "owner"):
        raise ApiError(403, "forbidden", message="Copying needs the right to edit both projects. Moving also needs an owner of the project it leaves.")
    u = auth.current(request)["username"]
    out = _try(lifecycle.transfer, roi_id, pid, body.to, u, move=body.move)
    accounts.audit(u, "area_moved" if body.move else "area_copied", roi_id, source=pid, to=body.to)
    return out


@router.put("/projects/{pid}/members", tags=["projects"])
def put_member(pid: str, body: Member, request: Request) -> list[dict]:
    _mine(request, pid, owner=True)
    u = auth.current(request)["username"]
    out = _try(projects.set_member, pid, body.username, body.role, u)
    accounts.audit(u, "project_member_set", pid, member=body.username, role=body.role)
    return out


@router.delete("/projects/{pid}/members/{username}", tags=["projects"])
def remove_member(pid: str, username: str, request: Request) -> list[dict]:
    """An owner removes anybody; a member can remove themselves."""
    u = auth.current(request)["username"]
    _mine(request, pid, owner=username.lower() != u.lower())
    out = _try(projects.set_member, pid, username, None, u)
    accounts.audit(u, "project_member_removed", pid, member=username)
    return out


# ------------------------------------------------------------------------------------------------------------ registration

class Register(Login):
    invite: str | None = Field(default=None, max_length=100)


@router.post("/auth/register", status_code=201, tags=["accounts"])
def register(body: Register, request: Request, response: Response) -> dict[str, Any]:
    """Create an account with an invitation (or without one where the server allows open registration) and sign in."""
    if not auth.enabled():
        raise ApiError(400, "invalid_input", "auth off", message="Sign-in is switched off on this server.")
    u = _guard(accounts.register, body.username, body.password, body.invite)
    accounts.audit(u["username"], "registered", role=u["role"], invited=bool(body.invite))
    projects.create("My project", u)
    return _signed_in(request, response, body.username, body.password)


@router.post("/auth/sign-out-elsewhere", tags=["accounts"])
def sign_out_elsewhere(request: Request) -> dict[str, int]:
    return {"ended": accounts.end_other_sessions(auth.current(request)["user_id"], auth.token_of(request))}


class InviteIn(BaseModel):
    role: Literal["viewer", "analyst", "admin"] = "viewer"
    shared_access: bool = True


@router.post("/admin/invites", status_code=201, tags=["accounts"])
def invite(body: InviteIn, request: Request) -> dict[str, Any]:
    """A code that creates one account. It is shown once and works for seven days."""
    u = auth.current(request)["username"]
    out = accounts.create_invite(u, body.role, body.shared_access)
    accounts.audit(u, "invite_created", role=body.role)
    return out


@router.get("/admin/invites", tags=["accounts"])
def all_invites() -> list[dict[str, Any]]:
    return accounts.invites()


@router.delete("/admin/invites/{invite_id}", tags=["accounts"])
def revoke_invite(invite_id: str, request: Request) -> dict[str, int]:
    """Makes an invitation that nobody has used worthless."""
    if not accounts.revoke_invite(invite_id):
        raise ApiError(404, "not_found", "invite")
    accounts.audit(auth.current(request)["username"], "invite_revoked")
    return {"revoked": 1}


@router.get("/admin/projects", tags=["projects"])
def all_projects() -> list[dict]:
    """Names, owners and sizes. An administrator does not see what is inside a private project without being added to it."""
    return projects.overview()


@router.get("/admin/storage", tags=["system"])
def storage_check() -> dict[str, Any]:
    """Files that belong to nothing and analyses whose files are missing. Only looks."""
    return {"keep_days": lifecycle.KEEP_DAYS, "items": lifecycle.orphans()}


@router.post("/admin/storage/clean", tags=["system"])
def storage_clean(request: Request) -> dict[str, int]:
    """Moves files that belong to nothing to the trash folder on the server, where they stay for the days named in /admin/storage."""
    out = lifecycle.set_aside()
    accounts.audit(auth.current(request)["username"], "storage_cleaned", None, **out)
    return out


@router.post("/admin/projects/{pid}/restore", tags=["projects"])
def admin_restore(pid: str, request: Request) -> dict[str, bool]:
    """For a project whose owner cannot do it. The administrator still does not see its contents."""
    _try(lifecycle.restore, pid)
    accounts.audit(auth.current(request)["username"], "project_restored", pid)
    return {"restored": True}


@router.get("/admin/errors", tags=["system"])
def recent_errors(limit: int = Query(50, ge=1, le=500)) -> list[dict]:
    """Unexpected errors since the database was created (the last 500)."""
    return accounts.errors(limit)
