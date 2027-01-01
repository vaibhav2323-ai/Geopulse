"""Users, sign-in sessions, roles and the audit log. Passwords are stored as scrypt hashes, session tokens as SHA-256 hashes."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import uuid

from . import db, event_store

ROLES = ("viewer", "analyst", "admin")
SESSION_DAYS = 14
MAX_FAILED, LOCK_MINUTES = 6, 15
# One text and one waiting time for a wrong name, a wrong password and a locked account. A different answer would tell which names exist.
WRONG = f"The user name or password is wrong. After {MAX_FAILED} wrong passwords an account is locked for {LOCK_MINUTES} minutes."
_N, _R, _P = 2 ** 15, 8, 3          # as strong as OWASP asks for, with 32 MB of memory for each check, so that a small server can answer several at once
IDLE_HOURS = 72                     # a sign-in that nobody uses ends earlier than the 14 days


class AccountError(ValueError):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, maxmem=2 ** 26, dklen=32)
    return f"scrypt${_N}${_R}${_P}${base64.b64encode(salt).decode()}${base64.b64encode(h).decode()}"


def verify_password(password: str, stored: str) -> bool:
    _, n, r, p, salt, h = stored.split("$")
    got = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), maxmem=2 ** 26, dklen=32)
    return hmac.compare_digest(got, base64.b64decode(h))


def outdated(stored: str) -> bool:
    return stored.split("$")[1:4] != [str(_N), str(_R), str(_P)]


def idle_hours() -> float:
    return max(0.25, float(os.environ.get("GEOPULSE_IDLE_HOURS", IDLE_HOURS)))


_DUMMY = None


# Words that lists of stolen passwords begin with, compared after common replacements (0 for o, 1 for l, 3 for e, 4 for a, 5 for s, 7 for t) and without signs.
_GUESSED = {"password", "passwort", "administrator", "welcome", "letmein", "iloveyou", "qwertyuiop", "changeme", "geopulse", "football", "baseball", "sunshine", "princess", "superman", "trustnol", "masterkey", "secret", "default"}


def check_new_password(password: str, username: str = "") -> None:
    if len(password) < 10:
        raise AccountError("The password needs at least 10 characters.")
    if username and username.lower() in password.lower():
        raise AccountError("The password must not contain the user name.")
    plain = re.sub(r"[^a-z]", "", password.lower().translate(str.maketrans("013457@$", "oleastas")))
    letters = re.sub(r"[^a-z]", "", re.sub(r"[^a-z]+$", "", password.lower()).translate(str.maketrans("013457@$", "oleastas")))      # without the numbers and signs at the end
    runs = ("abcdefghijklmnopqrstuvwxyz", "qwertyuiopasdfghjklzxcvbnm")
    if len(set(password)) < 5 or password.isdigit() or any(plain in r * 2 or plain in r[::-1] * 2 for r in runs) or letters in _GUESSED:
        raise AccountError("The password is too simple.")


def public(u: dict) -> dict:
    return {k: u[k] for k in ("user_id", "username", "role", "email", "disabled", "created_at", "last_login_at")} | {"disabled": bool(u["disabled"]), "shared_access": bool(u["shared_access"])}


def count_users() -> int:
    with event_store._connect_main() as c:
        return c.execute("SELECT COUNT(*) FROM gp_users").fetchone()[0]


def create_user(username: str, password: str, role: str = "viewer", email: str | None = None, *, only_if_first: bool = False, shared_access: bool = True) -> dict:
    username = username.strip()
    if not re.fullmatch(r"[A-Za-z0-9_.\-]{3,40}", username):
        raise AccountError("User names have 3 to 40 letters, digits, dots, dashes or underscores.")
    if role not in ROLES:
        raise AccountError(f"Unknown role '{role}'.")
    check_new_password(password, username)
    uid = "USR-" + uuid.uuid4().hex[:10].upper()
    hashed = hash_password(password)
    # one at a time over all servers: two that start together on an empty database would both create the first account
    with db.lock("accounts", event_store.DB_PATH, None), event_store._connect_main() as c:
        if c.execute("SELECT 1 FROM gp_users WHERE username=?", (username,)).fetchone():
            raise AccountError("This user name is already taken.")
        n = c.execute(f"INSERT INTO gp_users(user_id, username, password_hash, role, email, created_at, shared_access) SELECT ?,?,?,?,?,?,? "
                      f"{'WHERE NOT EXISTS (SELECT 1 FROM gp_users)' if only_if_first else ''}",
                      (uid, username, hashed, role, email, _iso(_now()), int(shared_access))).rowcount
        if not n:
            raise AccountError("The first account already exists. Sign in instead.")
    return get_user(uid)


def get_user(user_id: str) -> dict | None:
    with event_store._connect_main() as c:
        r = c.execute("SELECT * FROM gp_users WHERE user_id=?", (user_id,)).fetchone()
    return public(dict(r)) if r else None


def list_users() -> list[dict]:
    with event_store._connect_main() as c:
        return [public(dict(r)) for r in c.execute("SELECT * FROM gp_users ORDER BY created_at")]


def update_user(user_id: str, *, role: str | None = None, disabled: bool | None = None, password: str | None = None, email: str | None = None, shared_access: bool | None = None) -> dict:
    with event_store._connect_main() as c:
        c.begin_write()
        u = c.execute("SELECT * FROM gp_users WHERE user_id=?", (user_id,)).fetchone()
        if not u:
            raise AccountError("This user does not exist.")
        if role is not None and role not in ROLES:
            raise AccountError(f"Unknown role '{role}'.")
        if u["role"] == "admin" and ((role and role != "admin") or disabled):
            if c.execute("SELECT COUNT(*) FROM gp_users WHERE role='admin' AND disabled=0 AND user_id!=?", (user_id,)).fetchone()[0] == 0:
                raise AccountError("At least one active admin must remain.")
        if password is not None:
            check_new_password(password, u["username"])
            c.execute("UPDATE gp_users SET password_hash=?, failed_logins=0, locked_until=NULL WHERE user_id=?", (hash_password(password), user_id))
        if role is not None:
            c.execute("UPDATE gp_users SET role=? WHERE user_id=?", (role, user_id))
        if email is not None:
            c.execute("UPDATE gp_users SET email=? WHERE user_id=?", (email or None, user_id))
        if shared_access is not None:
            c.execute("UPDATE gp_users SET shared_access=? WHERE user_id=?", (int(shared_access), user_id))
        if disabled is not None:
            c.execute("UPDATE gp_users SET disabled=? WHERE user_id=?", (int(disabled), user_id))
        if password is not None or disabled:
            c.execute("DELETE FROM gp_sessions WHERE user_id=?", (user_id,))
    return get_user(user_id)


def login(username: str, password: str, user_agent: str = "") -> tuple[str, dict]:
    global _DUMMY
    with event_store._connect_main() as c:
        r = c.execute("SELECT * FROM gp_users WHERE username=?", (username.strip(),)).fetchone()
    if r is None:
        _DUMMY = _DUMMY or hash_password("no such user")
        verify_password(password, _DUMMY)  # same time as a real check, so names cannot be guessed from timing
        raise AccountError(WRONG)
    if r["locked_until"] and r["locked_until"] > _iso(_now()):
        verify_password(password, r["password_hash"])
        raise AccountError(WRONG)
    if not verify_password(password, r["password_hash"]):
        with event_store._connect_main() as c:
            c.execute("UPDATE gp_users SET failed_logins=failed_logins+1 WHERE user_id=?", (r["user_id"],))
            c.execute("UPDATE gp_users SET locked_until=?, failed_logins=0 WHERE user_id=? AND failed_logins>=?",
                      (_iso(_now() + timedelta(minutes=LOCK_MINUTES)), r["user_id"], MAX_FAILED))
        raise AccountError(WRONG)
    if r["disabled"]:
        raise AccountError("This account is switched off. Ask an admin.")
    fresh = hash_password(password) if outdated(r["password_hash"]) else None        # a password from an older version is stored in the stronger way from now on
    token = secrets.token_urlsafe(32)
    with event_store._connect_main() as c:
        c.execute("DELETE FROM gp_sessions WHERE expires_at < ?", (_iso(_now()),))
        c.execute("INSERT INTO gp_sessions(token_hash, user_id, created_at, expires_at, user_agent, last_seen_at) VALUES (?,?,?,?,?,?)",
                  (_token_hash(token), r["user_id"], _iso(_now()), _iso(_now() + timedelta(days=SESSION_DAYS)), user_agent[:200], _iso(_now())))
        c.execute("UPDATE gp_users SET failed_logins=0, locked_until=NULL, last_login_at=? WHERE user_id=?", (_iso(_now()), r["user_id"]))
        if fresh:
            c.execute("UPDATE gp_users SET password_hash=? WHERE user_id=? AND password_hash=?", (fresh, r["user_id"], r["password_hash"]))
    return token, get_user(r["user_id"])


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def user_for_token(token: str) -> dict | None:
    now = _now()
    with event_store._connect_main() as c:
        r = c.execute("SELECT u.*, s.project_id AS session_project, s.last_seen_at FROM gp_sessions s JOIN gp_users u ON u.user_id=s.user_id WHERE s.token_hash=? AND s.expires_at>? AND u.disabled=0 AND (s.last_seen_at IS NULL OR s.last_seen_at>?)",
                      (_token_hash(token), _iso(now), _iso(now - timedelta(hours=idle_hours())))).fetchone()
        if r and (r["last_seen_at"] or "") < _iso(now - timedelta(minutes=10)):        # not with every request, because that would be a write each time
            c.execute("UPDATE gp_sessions SET last_seen_at=? WHERE token_hash=?", (_iso(now), _token_hash(token)))
    return public(dict(r)) | {"session_project": r["session_project"]} if r else None


def set_project(token: str, project_id: str | None) -> None:
    """The project this sign-in works in from now on."""
    with event_store._connect_main() as c:
        c.execute("UPDATE gp_sessions SET project_id=? WHERE token_hash=?", (project_id, _token_hash(token)))


# ---------------------------------------------------------------- registration

INVITE_DAYS = 7


def registration() -> str:
    """"invite" (default): a one-time link from an administrator is needed. "open": anybody may register as a standard user without shared data."""
    return "open" if os.environ.get("GEOPULSE_REGISTRATION", "invite").lower() == "open" else "invite"


def create_invite(by: str, role: str = "viewer", shared_access: bool = True) -> dict:
    if role not in ROLES:
        raise AccountError(f"Unknown role '{role}'.")
    code, until = secrets.token_urlsafe(24), _iso(_now() + timedelta(days=INVITE_DAYS))
    with event_store._connect_main() as c:
        c.execute("DELETE FROM gp_invites WHERE used_at IS NULL AND expires_at < ?", (_iso(_now()),))
        c.execute("INSERT INTO gp_invites(token_hash, role, shared_access, created_by, created_at, expires_at) VALUES (?,?,?,?,?,?)", (_token_hash(code), role, int(shared_access), by, _iso(_now()), until))
    return {"code": code, "role": role, "shared_access": shared_access, "expires_at": until}


def invites() -> list[dict]:
    """Invitations of the last weeks. The code itself is never stored; `id` only names the row."""
    with event_store._connect_main() as c:
        rows = c.execute("SELECT * FROM gp_invites ORDER BY created_at DESC LIMIT 50").fetchall()
    now = _iso(_now())
    return [{"id": r["token_hash"][:16], "role": r["role"], "shared_access": bool(r["shared_access"]), "created_by": r["created_by"], "created_at": r["created_at"], "expires_at": r["expires_at"], "used_by": r["used_by"], "used_at": r["used_at"],
             "state": "used" if r["used_at"] else "open" if r["expires_at"] > now else "expired"} for r in rows]


def revoke_invite(invite_id: str) -> bool:
    with event_store._connect_main() as c:
        return c.execute("DELETE FROM gp_invites WHERE substr(token_hash, 1, 16)=? AND used_at IS NULL", (invite_id,)).rowcount > 0


def register(username: str, password: str, invite: str | None = None) -> dict:
    """Creates an account from an invitation, or as a standard user when registration is open. An invitation works once."""
    role, shared = "viewer", False
    if invite:
        with event_store._connect_main() as c:      # taken before the account is made, so that two people cannot use one link at the same moment
            r = c.execute("UPDATE gp_invites SET used_at=?, used_by=? WHERE token_hash=? AND used_at IS NULL AND expires_at>? RETURNING role, shared_access",
                          (_iso(_now()), username.strip()[:60], _token_hash(invite), _iso(_now()))).fetchone()
        if not r:
            raise AccountError("This invitation is not valid any more. Ask an administrator for a new one.")
        role, shared = r["role"], bool(r["shared_access"])
    elif registration() != "open":
        raise AccountError("You need an invitation to create an account here. Ask an administrator.")
    try:
        return create_user(username, password, role, shared_access=shared)
    except AccountError:
        if invite:      # a taken name or weak password does not use the invitation up
            with event_store._connect_main() as c:
                c.execute("UPDATE gp_invites SET used_at=NULL, used_by=NULL WHERE token_hash=?", (_token_hash(invite),))
        raise


def logout(token: str) -> None:
    with event_store._connect_main() as c:
        c.execute("DELETE FROM gp_sessions WHERE token_hash=?", (_token_hash(token),))


def end_other_sessions(user_id: str, token: str | None) -> int:
    with event_store._connect_main() as c:
        return c.execute("DELETE FROM gp_sessions WHERE user_id=? AND token_hash!=?", (user_id, _token_hash(token or ""))).rowcount


def sessions(user_id: str, token: str | None = None) -> list[dict]:
    """The open sign-ins of a person. `id` is a part of the hash, which cannot be used to sign in."""
    mine, now = _token_hash(token or ""), _now()
    with event_store._connect_main() as c:
        rows = c.execute("SELECT token_hash, created_at, last_seen_at, user_agent FROM gp_sessions WHERE user_id=? AND expires_at>? AND (last_seen_at IS NULL OR last_seen_at>?) ORDER BY created_at DESC",
                         (user_id, _iso(now), _iso(now - timedelta(hours=idle_hours())))).fetchall()
    return [{"id": r["token_hash"][:16], "created_at": r["created_at"], "last_seen_at": r["last_seen_at"], "device": r["user_agent"], "this_one": r["token_hash"] == mine} for r in rows]


def end_session(user_id: str, session_id: str) -> bool:
    with event_store._connect_main() as c:
        return c.execute("DELETE FROM gp_sessions WHERE user_id=? AND substr(token_hash, 1, 16)=?", (user_id, session_id)).rowcount > 0


def audit(username: str | None, action: str, target: str | None = None, **detail) -> None:
    with event_store._connect_main() as c:
        c.execute("INSERT INTO gp_audit(at, username, action, target, detail_json) VALUES (?,?,?,?,?)",
                  (_iso(_now()), username, action, target, json.dumps(detail, default=str) if detail else None))


# What the security log can be narrowed to. Everything else people did is under "work".
AUDIT = {"sign_in": ("login", "password_changed", "session_ended", "signed_out_everywhere", "registered", "first_admin_created"), "refused": ("login_failed", "access_denied", "rate_limited"),
         "people": ("user_created", "user_changed", "invite_created", "invite_revoked", "project_member_set", "project_member_removed")}


def audit_log(limit: int = 100, offset: int = 0, group: str | None = None, username: str | None = None) -> list[dict]:
    where, args = ["1=1"], []
    if group:
        names = AUDIT.get(group) or tuple(n for v in AUDIT.values() for n in v)
        where.append(f"action {'IN' if group in AUDIT else 'NOT IN'} ({','.join('?' * len(names))})")
        args += names
    if username:
        where.append("username=?")
        args.append(username)
    with event_store._connect_main() as c:
        rows = c.execute(f"SELECT * FROM gp_audit WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ? OFFSET ?", (*args, limit, offset)).fetchall()
    return [{k: r[k] for k in ("id", "at", "username", "action", "target")} | {"detail": json.loads(r["detail_json"]) if r["detail_json"] else None} for r in rows]


KEEP_ERRORS = 500


def record_error(request_id: str, method: str, path: str, exc: BaseException, username: str | None = None) -> None:
    """The last unexpected errors, for the administration page. The full trace is in the server log."""
    with event_store._connect_main() as c:
        c.execute("INSERT INTO gp_errors(at, request_id, method, path, kind, detail, username) VALUES (?,?,?,?,?,?,?)", (_iso(_now()), request_id, method, path[:300], type(exc).__name__, str(exc)[:500], username))
        c.execute("DELETE FROM gp_errors WHERE id <= (SELECT MAX(id) FROM gp_errors) - ?", (KEEP_ERRORS,))


def errors(limit: int = 50) -> list[dict]:
    with event_store._connect_main() as c:
        return [dict(r) for r in c.execute("SELECT * FROM gp_errors ORDER BY id DESC LIMIT ?", (limit,))]


def setup_code(data_dir: Path) -> str:
    """One-time code for creating the first admin in the browser. Only someone who can read the server's files or log has it."""
    p = data_dir / "setup_code.txt"
    if not p.exists():
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_hex(4))
    return p.read_text().strip()


def bootstrap(data_dir: Path) -> str | None:
    """Create the first admin from GEOPULSE_ADMIN_USER / GEOPULSE_ADMIN_PASSWORD, or return a setup code to show in the log."""
    if count_users():
        return None
    user, pw = os.environ.get("GEOPULSE_ADMIN_USER"), os.environ.get("GEOPULSE_ADMIN_PASSWORD")
    if user and pw:
        try:
            create_user(user, pw, "admin", only_if_first=True)
        except AccountError:
            if not count_users():       # a real problem, such as a weak password. Otherwise another server, started at the same moment, was first.
                raise
        return None
    return setup_code(data_dir)
