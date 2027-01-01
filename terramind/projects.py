"""Private projects. Each has its own database file and results folder; the main database keeps the list of projects, their members and accounts.

Roles in a project: an owner also manages members, an editor starts analyses and edits events, a viewer reads. The shared workspace (the data every
version before 1.2 had) has no project id: everybody with `shared_access` reads it, analysts and admins edit it."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import random
import threading
from typing import Any, Iterator
import uuid

from . import event_store

SHARED = "shared"
ROLES = ("owner", "editor", "viewer")
MAX_PER_USER = 20
_ready: set[str] = set()
_lock = threading.Lock()


class ProjectError(ValueError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def use(pid: str | None) -> Iterator[None]:
    """Everything inside reads and writes this project. None or "shared" is the shared workspace."""
    pid = None if pid == SHARED else pid
    if pid is not None:
        prepare(pid)
    t = event_store.PROJECT.set(pid)
    try:
        yield
    finally:
        event_store.PROJECT.reset(t)


def prepare(pid: str) -> None:
    """Creates or migrates the project's database, once per process."""
    key = str(event_store.project_dir(pid))
    if key in _ready:
        return
    with _lock:
        if key in _ready:
            return
        t = event_store.PROJECT.set(pid)
        try:
            event_store.init_db()
        finally:
            event_store.PROJECT.reset(t)
        _ready.add(key)


def scopes() -> list[str | None]:
    """The shared workspace and every project that is not archived."""
    with event_store._connect_main() as c:
        return [None, *(r[0] for r in c.execute("SELECT project_id FROM gp_projects WHERE archived_at IS NULL ORDER BY created_at"))]


# ---------------------------------------------------------------- access

def access(user: dict, pid: str | None) -> dict[str, Any] | None:
    """What this user may do in a project, or None when the project does not exist for them."""
    if pid in (None, SHARED):
        if user["user_id"] != "local" and not user.get("shared_access", True):
            return None
        return {"project_id": SHARED, "name": "Shared workspace", "description": "Open to everyone on this server who may see shared data.",
                "role": "owner" if user["role"] == "admin" else "editor" if user["role"] == "analyst" else "viewer", "can_edit": user["role"] in ("analyst", "admin"), "private": False}
    if user["user_id"] == "local":      # sign-in is switched off: one person owns everything on this computer
        sql, args = "SELECT p.*, 'owner' role FROM gp_projects p WHERE p.project_id=? AND p.archived_at IS NULL", (pid,)
    else:
        sql, args = "SELECT p.*, m.role FROM gp_projects p JOIN gp_project_members m USING(project_id) WHERE p.project_id=? AND m.user_id=? AND p.archived_at IS NULL", (pid, user["user_id"])
    with event_store._connect_main() as c:
        r = c.execute(sql, args).fetchone()
    return _out(r) if r else None


def _out(r) -> dict[str, Any]:
    return {"project_id": r["project_id"], "name": r["name"], "description": r["description"], "role": r["role"], "can_edit": r["role"] in ("owner", "editor"), "private": True, "created_at": r["created_at"]}


def list_for(user: dict) -> list[dict]:
    with event_store._connect_main() as c:
        if user["user_id"] == "local":
            rows = c.execute("SELECT p.*, 'owner' role, 1 members FROM gp_projects p WHERE archived_at IS NULL ORDER BY created_at").fetchall()
        else:
            rows = c.execute("SELECT p.*, m.role, (SELECT COUNT(*) FROM gp_project_members x WHERE x.project_id=p.project_id) members FROM gp_projects p JOIN gp_project_members m USING(project_id) "
                             "WHERE m.user_id=? AND p.archived_at IS NULL ORDER BY p.created_at", (user["user_id"],)).fetchall()
    shared = access(user, None)
    return ([shared] if shared else []) + [_out(r) | {"members": r["members"]} for r in rows]


# ---------------------------------------------------------------- changes

def create(name: str, user: dict, description: str = "") -> dict:
    name = name.strip()
    if not 1 <= len(name) <= 80:
        raise ProjectError("A project name has 1 to 80 characters.")
    pid = "PRJ-" + uuid.uuid4().hex[:12].upper()
    with event_store._connect_main() as c:
        owner = user["user_id"]
        if owner == "local":        # the row needs an account; on a computer without sign-in this is a placeholder nobody can sign in with
            c.execute("INSERT OR IGNORE INTO gp_users(user_id, username, password_hash, role, disabled, created_at) VALUES ('local', 'local', '!', 'viewer', 1, ?)", (_now(),))
        if c.execute("SELECT COUNT(*) FROM gp_projects WHERE owner_id=? AND archived_at IS NULL", (owner,)).fetchone()[0] >= MAX_PER_USER:
            raise ProjectError(f"One person can own {MAX_PER_USER} projects. Archive one first.")
        c.execute("INSERT INTO gp_projects(project_id, name, description, owner_id, created_at) VALUES (?,?,?,?,?)", (pid, name, description.strip()[:500], owner, _now()))
        c.execute("INSERT INTO gp_project_members VALUES (?,?,?,?,?)", (pid, owner, "owner", user["username"], _now()))
    prepare(pid)
    return access(user, pid)


def update(pid: str, *, name: str | None = None, description: str | None = None) -> None:
    with event_store._connect_main() as c:
        if name is not None:
            if not 1 <= len(name.strip()) <= 80:
                raise ProjectError("A project name has 1 to 80 characters.")
            c.execute("UPDATE gp_projects SET name=? WHERE project_id=?", (name.strip(), pid))
        if description is not None:
            c.execute("UPDATE gp_projects SET description=? WHERE project_id=?", (description.strip()[:500], pid))


def archive(pid: str) -> None:
    """Hides the project from everybody and stops its checks. Its files stay on the server, so an administrator can bring it back."""
    with event_store._connect_main() as c:
        c.execute("UPDATE gp_projects SET archived_at=? WHERE project_id=?", (_now(), pid))
        c.execute("UPDATE gp_sessions SET project_id=NULL WHERE project_id=?", (pid,))
        c.execute("DELETE FROM gp_busy_projects WHERE project_id=?", (pid,))


def members(pid: str) -> list[dict]:
    with event_store._connect_main() as c:
        return [dict(r) for r in c.execute("SELECT m.user_id, u.username, m.role, m.added_by, m.added_at FROM gp_project_members m JOIN gp_users u USING(user_id) WHERE m.project_id=? ORDER BY m.added_at", (pid,))]


def set_member(pid: str, username: str, role: str | None, by: str) -> list[dict]:
    """Adds a person, changes their role, or removes them (role None). A project always keeps an owner."""
    if role is not None and role not in ROLES:
        raise ProjectError(f"Unknown project role '{role}'.")
    with event_store._connect_main() as c:
        c.begin_write()
        u = c.execute("SELECT user_id FROM gp_users WHERE username=? AND disabled=0", (username.strip(),)).fetchone()
        if not u:
            raise ProjectError("There is no active account with this user name.")
        now = c.execute("SELECT role FROM gp_project_members WHERE project_id=? AND user_id=?", (pid, u[0])).fetchone()
        if now and now[0] == "owner" and role != "owner" and c.execute("SELECT COUNT(*) FROM gp_project_members WHERE project_id=? AND role='owner'", (pid,)).fetchone()[0] == 1:
            raise ProjectError("A project needs at least one owner. Make somebody else an owner first.")
        if role is None:
            if not now:
                raise ProjectError("This person is not a member.")
            c.execute("DELETE FROM gp_project_members WHERE project_id=? AND user_id=?", (pid, u[0]))
            c.execute("UPDATE gp_sessions SET project_id=NULL WHERE project_id=? AND user_id=?", (pid, u[0]))
        else:
            c.execute("INSERT INTO gp_project_members VALUES (?,?,?,?,?) ON CONFLICT(project_id, user_id) DO UPDATE SET role=excluded.role", (pid, u[0], role, by, _now()))
    return members(pid)


def overview() -> list[dict]:
    """For administrators: which projects exist and how big they are. It does not open their contents."""
    with event_store._connect_main() as c:
        rows = [dict(r) for r in c.execute("SELECT p.project_id, p.name, u.username owner, p.created_at, p.archived_at, p.deleted_at, (SELECT COUNT(*) FROM gp_project_members m WHERE m.project_id=p.project_id) members "
                                           "FROM gp_projects p JOIN gp_users u ON u.user_id=p.owner_id ORDER BY p.created_at DESC")]
    from . import db, lifecycle

    for r in rows:
        places = {event_store.project_dir(r["project_id"]).resolve(), (lifecycle.base() / "projects" / r["project_id"]).resolve()}
        r["size_mb"] = round((sum(map(lifecycle.size, places)) + db.size_bytes(r["project_id"])) / 1e6, 1)
    return rows


# ---------------------------------------------------------------- job queue over all projects

def busy() -> list[str]:
    with event_store._connect_main() as c:
        return [r[0] for r in c.execute("SELECT b.project_id FROM gp_busy_projects b JOIN gp_projects p USING(project_id) WHERE p.archived_at IS NULL")]


def claim_job(worker: str, kinds: list[str] | None = None) -> dict | None:
    """The next queued job of any project. Projects take turns in random order, so that one large area cannot hold up everybody else."""
    order: list[str | None] = [None, *busy()]
    random.shuffle(order)
    for pid in order:
        with use(pid):
            job = event_store.claim_job(worker, kinds)
            if job:
                return job | {"project_id": pid}
            if pid is not None and not event_store.active_jobs():
                with event_store._connect_main() as c:
                    c.execute("DELETE FROM gp_busy_projects WHERE project_id=?", (pid,))
                if event_store.active_jobs():       # a job arrived between the two statements
                    event_store._has_work()
    return None


def active_jobs_of(username: str) -> int:
    """Jobs of one person that wait or run, in all projects."""
    n = 0
    for pid in [None, *busy()]:
        with use(pid):
            n += event_store.active_jobs(username)
    return n


def for_each(fn) -> None:
    """Runs fn() once inside the shared workspace and every open project."""
    for pid in scopes():
        with use(pid):
            fn()


def for_busy(fn) -> None:
    for pid in [None, *busy()]:
        with use(pid):
            fn()


