"""Routes for projects, their members, registration by invitation, and the administrator's view of both."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, Field

from terramind import accounts, projects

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


@router.delete("/projects/{pid}", tags=["projects"])
def archive_project(pid: str, request: Request) -> dict[str, Any]:
    """Archives the project: nobody can open it any more and its checks stop. The files stay until an administrator removes them."""
    _mine(request, pid, owner=True)
    projects.archive(pid)
    accounts.audit(auth.current(request)["username"], "project_archived", pid)
    return {"archived": True}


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


@router.get("/admin/projects", tags=["projects"])
def all_projects() -> list[dict]:
    """Names, owners and sizes. An administrator does not see what is inside a private project without being added to it."""
    return projects.overview()


@router.get("/admin/errors", tags=["system"])
def recent_errors(limit: int = Query(50, ge=1, le=500)) -> list[dict]:
    """Unexpected errors since the database was created (the last 500)."""
    return accounts.errors(limit)
