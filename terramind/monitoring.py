"""Scheduled monitoring: stored areas, due-time claims, run history and notifications.

`tick()` is called by the background scheduler (terramind_api.worker). It claims every monitor whose time has come with one
atomic UPDATE, so several workers never start the same check twice, and queues a real job that asks the satellite archive for
images newer than the last one seen."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import ipaddress
import json
import logging
import os
import smtplib
import socket
from email.message import EmailMessage
from typing import Any, Callable
from urllib.parse import urlparse
import uuid

import certifi
import urllib3

from . import automation, event_store
from .geo import area_km2, roi_bounds

log = logging.getLogger("terramind.monitoring")
MAX_FAILURES = 5
INTERVALS = {"hourly": 60, "every 6 hours": 360, "daily": 1440, "every 5 days": 7200, "weekly": 10080, "monthly": 43200}
DEFAULT_PARAMS = {"sensor": "sentinel-2-l2a-aws", "index": "ndvi", "threshold": 0.2, "max_cloud": 40.0, "min_pixels": 6, "min_clear_fraction": 0.3,
                  "detectors": ["index"], "max_grid_dimension": 1000, "resolution_m": None, "rules": automation.RULES}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _plus(minutes: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat(timespec="seconds")


def _row(r) -> dict | None:
    if r is None:
        return None
    d = dict(r)
    for k in ("params_json", "notify_json"):
        d[k[:-5]] = json.loads(d.pop(k))
    d["geometry"] = json.loads(d.pop("geometry_geojson"))
    d["enabled"] = bool(d["enabled"])
    return d


def create(name: str, geometry: dict, interval_minutes: int, params: dict | None = None, notify: dict | None = None, user: str | None = None, start_now: bool = True) -> dict:
    mid = "MON-" + uuid.uuid4().hex[:10].upper()
    with event_store._connect() as c:
        c.execute("INSERT INTO gp_monitors(monitor_id, name, geometry_geojson, params_json, interval_minutes, notify_json, next_run_at, created_by, created_at, updated_at) "
                  "VALUES (?,?,?,?,?,?,?,?,?,?)", (mid, name, json.dumps(geometry), json.dumps(DEFAULT_PARAMS | (params or {})), interval_minutes,
                                                   json.dumps(notify or {}), _now() if start_now else _plus(interval_minutes), user, _now(), _now()))
    return get(mid)


def get(monitor_id: str) -> dict | None:
    with event_store._connect() as c:
        return _row(c.execute("SELECT * FROM gp_monitors WHERE monitor_id=?", (monitor_id,)).fetchone())


def list_all() -> list[dict]:
    with event_store._connect() as c:
        rows = [_row(r) for r in c.execute("SELECT * FROM gp_monitors ORDER BY created_at DESC")]
        for m in rows:
            m["runs"] = c.execute("SELECT COUNT(*) FROM gp_monitor_runs WHERE monitor_id=?", (m["monitor_id"],)).fetchone()[0]
            m["area_km2"] = round(area_km2(m["geometry"]), 2)
            m["bbox"] = list(roi_bounds(m["geometry"]))
    return rows


def update(monitor_id: str, **f) -> dict | None:
    cols = {"name": f.get("name"), "interval_minutes": f.get("interval_minutes"), "enabled": None if f.get("enabled") is None else int(f["enabled"]),
            "params_json": None if f.get("params") is None else json.dumps(f["params"]), "notify_json": None if f.get("notify") is None else json.dumps(f["notify"]),
            "next_run_at": f.get("next_run_at"), "last_acquisition": f.get("last_acquisition")}
    sets = {k: v for k, v in cols.items() if v is not None}
    if f.get("interval_minutes"):
        sets.setdefault("next_run_at", _plus(f["interval_minutes"]))
    if f.get("enabled"):
        sets["consecutive_failures"] = 0
        sets.setdefault("next_run_at", _now())
    if sets:
        with event_store._connect() as c:
            c.execute(f"UPDATE gp_monitors SET {', '.join(k + '=?' for k in sets)}, updated_at=? WHERE monitor_id=?", (*sets.values(), _now(), monitor_id))
    return get(monitor_id)


def delete(monitor_id: str) -> bool:
    with event_store._connect() as c:
        return c.execute("DELETE FROM gp_monitors WHERE monitor_id=?", (monitor_id,)).rowcount > 0


def runs(monitor_id: str | None = None, limit: int = 50) -> list[dict]:
    with event_store._connect() as c:
        rows = c.execute("SELECT r.*, m.name AS monitor_name FROM gp_monitor_runs r JOIN gp_monitors m USING(monitor_id)" + (" WHERE r.monitor_id=?" if monitor_id else "")
                         + " ORDER BY COALESCE(r.started_at, r.scheduled_for) DESC LIMIT ?", ((monitor_id, limit) if monitor_id else (limit,))).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["log"] = json.loads(d.pop("log_json"))
        err = d.pop("error_json")
        d["error"] = json.loads(err) if err else None
        out.append(d)
    return out


def _start_run(monitor_id: str, trigger: str, scheduled: str) -> str:
    rid = "MRUN-" + uuid.uuid4().hex[:10].upper()
    with event_store._connect() as c:
        c.execute("INSERT INTO gp_monitor_runs(run_id, monitor_id, trigger, status, scheduled_for) VALUES (?,?,?,?,?)", (rid, monitor_id, trigger, "queued", scheduled))
    return rid


def enqueue(monitor: dict, trigger: str, scheduled: str | None = None, user: str | None = None) -> str:
    rid = _start_run(monitor["monitor_id"], trigger, scheduled or _now())
    event_store.create_job("JOB-" + rid[5:], "monitor", {"monitor_id": monitor["monitor_id"], "monitor_run_id": rid, "roi_name": monitor["name"]}, created_by=user)
    return rid


def tick(limit: int = 20) -> list[str]:
    """Claim due monitors and queue one check for each. Returns the queued monitor-run ids."""
    started = []
    with event_store._connect() as c:
        due = [_row(r) for r in c.execute("SELECT * FROM gp_monitors WHERE enabled=1 AND next_run_at<=? ORDER BY next_run_at LIMIT ?", (_now(), limit))]
    for m in due:
        with event_store._connect() as c:
            won = c.execute("UPDATE gp_monitors SET next_run_at=?, updated_at=? WHERE monitor_id=? AND next_run_at=? AND enabled=1",
                            (_plus(m["interval_minutes"]), _now(), m["monitor_id"], m["next_run_at"])).rowcount
            busy = c.execute("SELECT 1 FROM gp_monitor_runs WHERE monitor_id=? AND status IN ('queued','running')", (m["monitor_id"],)).fetchone()
        if won and not busy:
            started.append(enqueue(m, "schedule", m["next_run_at"]))
    return started


def _set_run(rid: str, **f) -> None:
    f = {("log_json" if k == "log" else "error_json" if k == "error" else k): (json.dumps(v, default=str) if k in ("log", "error") else v) for k, v in f.items()}
    with event_store._connect() as c:
        c.execute(f"UPDATE gp_monitor_runs SET {', '.join(k + '=?' for k in f)} WHERE run_id=?", (*f.values(), rid))


def run_check(monitor_id: str, rid: str, analyse: Callable[[dict, list], dict], *, catalog=None, today: date | None = None, follow_up: Callable[[dict, dict, dict], list[str]] | None = None) -> dict[str, Any]:
    """One monitoring check. `analyse(monitor, observations)` runs the normal investigation and returns its counts.
    `follow_up(monitor, alert, rules)` starts the investigation or report that the monitor's rules ask for."""
    from .sensors import get_profile
    from .stac_service import search_observations
    from .workflow import open_catalog_for

    m = get(monitor_id)
    if m is None:
        raise ValueError("This monitor was deleted.")
    lines: list[dict] = []

    def say(msg: str) -> None:
        lines.append({"at": _now(), "message": msg})
        _set_run(rid, log=lines)

    _set_run(rid, status="running", started_at=_now())
    today = today or date.today()
    p = m["params"]
    profile = get_profile(p["sensor"])
    last = m["last_acquisition"]
    try:
        # One earlier image is needed as the "before" side, so the search reaches back further than the last image seen.
        lookback = date.fromisoformat(last[:10]) - timedelta(days=90) if last else today - timedelta(days=180)
        say(f"Asking {profile.display_name} for images from {lookback} to {today}, cloud up to {p['max_cloud']:.0f} %")
        found = search_observations(catalog or open_catalog_for(profile), m["geometry"], lookback, today, profile=profile, max_cloud=p["max_cloud"], max_items=200)
        obs = sorted(found["observations"], key=lambda o: o.acquired_at)
        new = [o for o in obs if not last or o.acquired_at > last]
        first_check = last is None
        say(f"{len(obs)} usable catalogue images, {len(new)} newer than the last one seen ({last[:10] if last else 'first check'})")
        res: dict[str, Any] = {"new_observations": len(new), "checked_from": lookback.isoformat()}
        if not new or len(obs) < 2:
            msg = "No new image since the last check." if not new else "Only one image is available so far, so nothing can be compared yet."
            say(msg)
            _finish(m, rid, "succeeded", msg, lines, res, new[-1].acquired_at if new else None)
            return res
        before = [o for o in obs if o not in new]
        chosen = obs[-4:] if first_check else (before[-1:] + new)[-6:]
        if len(chosen) < 2:
            chosen = obs[-2:]
        say("Comparing " + ", ".join(o.date for o in chosen))
        out = analyse(m, chosen)
        res |= {k: out[k] for k in ("detections", "events_created", "events_updated", "investigation_id")}
        msg = f"{len(new)} new image(s): {out['detections']} change patches, {out['events_created']} new events, {out['events_updated']} updated events."
        say(msg)
        if out["events_created"] or out["events_updated"]:
            rules = automation.RULES | (p.get("rules") or {})
            alert = automation.explain_alert(m["name"], out.get("created_ids") or [], out.get("updated_ids") or [], rules)
            if alert:
                notify(m, "change_detected", alert["title"], alert["body"] + f"\nImages compared: {chosen[0].date} to {chosen[-1].date}.", f"/?event={alert['events'][0]}", say)
                if follow_up:
                    for line in follow_up(m, alert, rules):
                        say(line)
            else:
                say(f"No alert: no change reaches your alert level of {rules['min_priority']:.0f}.")
        _finish(m, rid, "succeeded", msg, lines, res, new[-1].acquired_at)
        return res
    except Exception as exc:
        text = f"{type(exc).__name__}: {str(exc)[:400]}"
        say(f"Failed: {text}")
        _finish(m, rid, "failed", "The check failed. It will be tried again at the next scheduled time.", lines, {"error": {"detail": text}}, None)
        raise


def _finish(m: dict, rid: str, status: str, msg: str, lines: list, res: dict, latest: str | None) -> None:
    _set_run(rid, status=status, finished_at=_now(), message=msg, log=lines, **res)
    failures = 0 if status == "succeeded" else m["consecutive_failures"] + 1
    with event_store._connect() as c:
        c.execute("UPDATE gp_monitors SET last_run_at=?, last_status=?, last_acquisition=COALESCE(?, last_acquisition), consecutive_failures=?, enabled=CASE WHEN ?>=? THEN 0 ELSE enabled END, updated_at=? WHERE monitor_id=?",
                  (_now(), status, latest, failures, failures, MAX_FAILURES, _now(), m["monitor_id"]))
    if failures >= MAX_FAILURES:
        notify(m, "monitor_paused", f"Monitoring of {m['name']} was paused", f"The last {failures} checks failed. Open the monitor to see the log and switch it on again.", "/monitoring/")


# ---------------------------------------------------------------- notifications

def _public_address(url: str) -> str | None:
    """The address behind a webhook, when it is https and public: it must not reach services inside the server's own network."""
    try:
        u = urlparse(url)
        if u.scheme != "https" or not u.hostname or u.username or u.password:
            return None
        found = [a[4][0] for a in socket.getaddrinfo(u.hostname, u.port or 443, type=socket.SOCK_STREAM)]
        return found[0] if found and all(ipaddress.ip_address(a).is_global for a in found) else None
    except (OSError, ValueError):
        return None


def _safe_webhook(url: str) -> bool:
    return _public_address(url) is not None


def _call_webhook(url: str, doc: dict) -> int:
    """Sends to exactly the address that was checked. Asking for the name a second time could give an address inside of this network (DNS rebinding)."""
    address, u = _public_address(url), urlparse(url)
    if not address:
        raise ValueError("address not allowed")
    with urllib3.HTTPSConnectionPool(address, u.port or 443, server_hostname=u.hostname, assert_hostname=u.hostname, ca_certs=os.environ.get("REQUESTS_CA_BUNDLE") or certifi.where(), timeout=10, retries=False) as pool:
        r = pool.request("POST", (u.path or "/") + (f"?{u.query}" if u.query else ""), body=json.dumps(doc).encode(), headers={"Host": u.netloc, "Content-Type": "application/json"}, redirect=False, preload_content=False)
        r.close()
        return r.status


def notify(m: dict, kind: str, title: str, body: str, link: str | None = None, say: Callable[[str], None] = lambda s: None) -> int:
    """In-app notification for every active user (or only the monitor's owner), plus e-mail and webhook when configured."""
    sent: dict[str, str] = {}
    n = m.get("notify") or {}
    base = os.environ.get("GEOPULSE_PUBLIC_URL", "").rstrip("/")
    if n.get("email") and os.environ.get("GEOPULSE_SMTP_HOST"):
        try:
            msg = EmailMessage()
            msg["Subject"], msg["From"], msg["To"] = f"GeoPulse: {title}", os.environ.get("GEOPULSE_SMTP_FROM", "geopulse@localhost"), n["email"]
            msg.set_content(f"{body}\n\n{base + link if base and link else ''}\n")
            with smtplib.SMTP(os.environ["GEOPULSE_SMTP_HOST"], int(os.environ.get("GEOPULSE_SMTP_PORT", "587")), timeout=15) as s:
                if os.environ.get("GEOPULSE_SMTP_TLS", "1") != "0":
                    s.starttls()
                if os.environ.get("GEOPULSE_SMTP_USER"):
                    s.login(os.environ["GEOPULSE_SMTP_USER"], os.environ.get("GEOPULSE_SMTP_PASSWORD", ""))
                s.send_message(msg)
            sent["email"] = "sent"
        except Exception as exc:  # a failing mail server must not lose the in-app notification; the reason is stored
            sent["email"] = f"failed: {type(exc).__name__}"
    elif n.get("email"):
        sent["email"] = "not sent: no mail server is configured"
    if n.get("webhook"):
        try:
            status = _call_webhook(n["webhook"], {"kind": kind, "title": title, "body": body, "link": base + link if base and link else link, "monitor_id": m["monitor_id"]})
            sent["webhook"] = f"HTTP {status}"
        except Exception as exc:
            sent["webhook"] = f"failed: {type(exc).__name__}"
    with event_store._connect() as c:
        i = c.execute("INSERT INTO gp_notifications(created_at, username, kind, title, body, link, monitor_id, delivery_json) VALUES (?,?,?,?,?,?,?,?) RETURNING id",
                      (_now(), m.get("created_by"), kind, title, body, link, m["monitor_id"], json.dumps(sent))).fetchone()[0]
    say("Notification created" + "".join(f"; {k} {v}" for k, v in sent.items()))
    return i


def notifications(username: str | None, unread_only: bool = False, limit: int = 50) -> dict:
    where = "(username IS NULL OR username=?)" + (" AND read_at IS NULL" if unread_only else "")
    with event_store._connect() as c:
        rows = [dict(r) for r in c.execute(f"SELECT * FROM gp_notifications WHERE {where} ORDER BY id DESC LIMIT ?", (username, limit))]
        unread = c.execute("SELECT COUNT(*) FROM gp_notifications WHERE (username IS NULL OR username=?) AND read_at IS NULL", (username,)).fetchone()[0]
    for r in rows:
        r["delivery"] = json.loads(r.pop("delivery_json"))
    return {"items": rows, "unread": unread}


def mark_read(username: str | None, ids: list[int] | None = None) -> int:
    with event_store._connect() as c:
        q = "UPDATE gp_notifications SET read_at=? WHERE read_at IS NULL AND (username IS NULL OR username=?)"
        args: list = [_now(), username]
        if ids is not None:
            q += f" AND id IN ({','.join('?' * len(ids)) or 'NULL'})"
            args += ids
        return c.execute(q, args).rowcount
