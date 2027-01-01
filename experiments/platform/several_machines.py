"""SIMULATED machines: each "machine" is a container on a network of its own, and its cables (networks) are pulled while people work. Everything runs on one real computer, so this
says nothing about real network speed, clocks that differ, or a real shared disk.

  several_machines.py IMAGE OUT.json [--seconds 60]         needs Docker; starts and removes its own containers, networks and volumes (names begin with gpsim-)

machine "data": PostgreSQL.  a, b: web servers.  c, d: workers.  front: Caddy, which finds both servers.
Every machine reaches the data machine over its own network, so one of them can be cut off alone."""
import concurrent.futures as cf
import json
import os
import random
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

IMAGE, OUT = sys.argv[1:3]
SECONDS = int(sys.argv[sys.argv.index("--seconds") + 1]) if "--seconds" in sys.argv else 60
PW = "Simulated-Machines-7"
P = "gpsim-"
CADDY = """:8080 {
	reverse_proxy gpsim-a:8000 gpsim-b:8000 {
		lb_policy least_conn
		lb_try_duration 5s
		fail_duration 10s
		health_uri /api/health/ready
		health_interval 3s
		health_timeout 3s
	}
}"""


def sh(*a, ok=True):
    r = subprocess.run(a, capture_output=True, text=True)
    if ok and r.returncode:
        raise RuntimeError(" ".join(a)[:200] + "\n" + r.stderr[-800:])
    return r.stdout.strip()


def clean():
    for kind, ls, rm in (("container", ["docker", "ps", "-aq", "--filter", f"name={P}"], ["docker", "rm", "-fv"]), ("network", ["docker", "network", "ls", "-q", "--filter", f"name={P}"], ["docker", "network", "rm"]),
                         ("volume", ["docker", "volume", "ls", "-q", "--filter", f"name={P}"], ["docker", "volume", "rm"])):
        ids = sh(*ls).split()
        if ids:
            sh(*rm, *ids, ok=False)


def app(name, *cmd):
    env = {"GEOPULSE_DATABASE_URL": f"postgresql://geopulse:{PW}@gpsim-data:5432/geopulse", "GEOPULSE_EMBEDDED_WORKER": "0", "GEOPULSE_TRUST_PROXY": "1", "TERRAMIND_DATA_DIR": "/data", "GEOPULSE_ADMIN_USER": "admin", "GEOPULSE_ADMIN_PASSWORD": PW,
           "GEOPULSE_LLM_URL": "http://127.0.0.1:9", "GEOPULSE_EMBED_URL": "http://127.0.0.1:9", "GEOPULSE_RATE_LIMIT": "0"}
    sh("docker", "create", "--name", P + name, "--hostname", name, "--network", f"{P}net-{name}", "-v", f"{P}files:/data", *[x for k, v in env.items() for x in ("-e", f"{k}={v}")], IMAGE, *cmd)
    sh("docker", "start", P + name)


BASE = ""


class User:
    def __init__(self):
        self.cookie = ""

    def __call__(self, path, body=None, method=None, timeout=40):
        r = urllib.request.Request(BASE + path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json", "Cookie": self.cookie}, method=method or ("GET" if body is None else "POST"))
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(r, timeout=timeout) as a:
                if c := a.headers.get("Set-Cookie"):
                    self.cookie = c.split(";")[0]
                return a.status, json.loads(a.read() or b"null") if "json" in a.headers.get("Content-Type", "") else len(a.read())
        except urllib.error.HTTPError as e:
            return e.code, e.read()[:200].decode(errors="replace")
        except Exception as e:
            return 0, type(e).__name__

    def sign_in(self):
        s, d = self("/api/auth/login", {"username": "admin", "password": PW})
        assert s == 200, (s, d)
        return self


def main():
    global BASE
    clean()
    t0, log = time.time(), {"simulated": "all machines are containers on one computer", "steps": []}

    def step(name, **k):
        log["steps"].append({"at_s": round(time.time() - t0, 1), "step": name} | k)
        print(json.dumps(log["steps"][-1]), flush=True)
    try:
        for m in "abcd":
            sh("docker", "network", "create", f"{P}net-{m}")
        sh("docker", "network", "create", f"{P}front")
        sh("docker", "volume", "create", f"{P}files")
        sh("docker", "create", "--name", P + "data", "--network", f"{P}net-a", "--shm-size", "256m", "-e", "POSTGRES_USER=geopulse", "-e", f"POSTGRES_PASSWORD={PW}", "-e", "POSTGRES_DB=geopulse", "postgis/postgis:16-3.4", "postgres", "-c", "max_connections=120")
        for m in "bcd":
            sh("docker", "network", "connect", f"{P}net-{m}", P + "data")
        sh("docker", "start", P + "data")
        for _ in range(60):
            if "accepting" in sh("docker", "exec", P + "data", "pg_isready", "-h", "127.0.0.1", "-U", "geopulse", "-d", "geopulse", ok=False):
                break
            time.sleep(1)
        for m in "ab":
            app(m)
            sh("docker", "network", "connect", f"{P}front", P + m)
        for m in "cd":
            app(m, "python", "-m", "terramind_api.worker")
        cfg = f"/tmp/{P}Caddyfile"
        open(cfg, "w").write(CADDY)
        sh("docker", "create", "--name", P + "front", "--network", f"{P}front", "-p", "127.0.0.1::8080", "caddy:2-alpine")
        sh("docker", "cp", cfg, f"{P}front:/etc/caddy/Caddyfile")
        sh("docker", "start", P + "front")
        BASE = "http://" + sh("docker", "port", P + "front", "8080").split("\n")[0]
        boss = User()
        for _ in range(90):
            if boss("/api/health/ready")[0] == 200:
                break
            time.sleep(1)
        boss.sign_in()
        step("started: 2 web servers, 2 workers, PostgreSQL, proxy")
        for i in range(12):
            boss("/api/rois", {"name": f"Area {i}", "geometry": {"type": "Polygon", "coordinates": [[[73 + i / 50, 18.5], [73.01 + i / 50, 18.5], [73.01 + i / 50, 18.51], [73 + i / 50, 18.5]]]}})

        # people who work all the time
        rows, stop, lock = [], threading.Event(), threading.Lock()
        paths = ["/api/overview", "/api/events?page_size=20", "/api/rois", "/api/jobs?limit=10", "/api/projects", "/api/events?page=2&page_size=20", "/api/meta", "/overview/"]

        def person(k):
            u, rng = User().sign_in(), random.Random(k)
            while not stop.is_set():
                t = time.time()
                s, d = u(rng.choice(paths))
                with lock:
                    rows.append((t - t0, s, time.time() - t, d if s in (0, 500, 502, 503) else ""))
                time.sleep(rng.uniform(0.05, 0.4))
        people = [threading.Thread(target=person, args=(k,), daemon=True) for k in range(16)]
        [p.start() for p in people]

        def during(name, seconds):
            a = time.time() - t0
            time.sleep(seconds)
            with lock:
                x = [r for r in rows if r[0] >= a]
            ms = sorted(r[2] for r in x) or [0]
            bad = [r for r in x if r[1] not in (200, 304)]
            return dict(phase=name, requests=len(x), failed=len(bad), kinds={str(s): sum(r[1] == s for r in bad) for s in {r[1] for r in bad}}, median_ms=round(1000 * ms[len(ms) // 2]), p95_ms=round(1000 * ms[int(len(ms) * .95)]), slowest_s=round(ms[-1], 1))
        part = max(8, SECONDS // 6)
        step("all machines well", **during("normal", part))

        # reports on areas without changes: short work that needs no internet
        def start_jobs(n):
            ids = []
            for i in range(n):
                x = 73 + i / 50
                s, d = boss("/api/actions/report", {"name": f"Area {i}", "geometry": {"type": "Polygon", "coordinates": [[[x, 18.5], [x + .01, 18.5], [x + .01, 18.51], [x, 18.5]]]}})
                if s == 202:
                    ids.append(d["job_id"])
            return ids

        def finish(ids, limit=260):      # a silent worker counts as lost after 180 s
            t = time.time()
            while time.time() - t < limit:
                states = {}
                for i in ids:
                    s, d = boss(f"/api/jobs/{i}")
                    states[i] = d["status"] if s == 200 else f"http {s}"
                if all(v in ("succeeded", "failed", "cancelled") for v in states.values()):
                    break
                time.sleep(1)
            again = int(sh("docker", "exec", P + "data", "psql", "-U", "geopulse", "-d", "geopulse", "-Atc", f"SELECT COUNT(*) FROM geopulse.tm_jobs WHERE attempts > 1 AND job_id = ANY('{{{','.join(ids)}}}')"))
            return {"seconds": round(time.time() - t, 1), "states": {v: list(states.values()).count(v) for v in set(states.values())}, "taken_over": again}

        sh("docker", "network", "disconnect", f"{P}net-b", P + "b")
        step("cable of web server b to the database cut", **during("one server without database", part))
        sh("docker", "network", "connect", f"{P}net-b", P + "b")
        step("cable of b back", **during("after reconnecting", part))
        sh("docker", "kill", P + "a")
        step("web server a killed", **during("one server dead", part))
        sh("docker", "start", P + "a")
        time.sleep(6)
        step("web server a started again", **during("both servers", part))

        ids = start_jobs(40)
        time.sleep(1.5)
        sh("docker", "network", "disconnect", f"{P}net-c", P + "c")
        step("worker c cut off while jobs wait or run", jobs=len(ids), **finish(ids))
        sh("docker", "network", "connect", f"{P}net-c", P + "c")
        ids = start_jobs(40)
        time.sleep(1.5)
        sh("docker", "kill", P + "d")
        step("worker d killed, c back on the network", jobs=len(ids), **finish(ids))
        sh("docker", "start", P + "d")

        sh("docker", "restart", "-t", "5", P + "data")
        step("database restarted", **during("database restart", part))
        time.sleep(5)
        step("after the database restart", **during("recovered", part))
        ids = start_jobs(12)
        step("jobs after everything", jobs=len(ids), **finish(ids))
        boss.sign_in()
        s, h = boss("/api/admin/health")
        step("health page", status=s, machines=[(m["host"], m["role"], m["alive"]) for m in h["machines"]] if s == 200 else h, problems=[p["text"] for p in h["problems"]] if s == 200 else None, connections=h.get("connections") if s == 200 else None)
        s, n = boss("/api/rois")
        step("nothing lost", areas=len(n) if isinstance(n, list) else n, duplicates=len(n) - len({x["roi_id"] for x in n}) if isinstance(n, list) else None)
        stop.set()
        log["errors"] = sorted({str(r[3])[:160] for r in rows if r[1] in (0, 500, 502, 503)})[:12]
        log["total"] = {"requests": len(rows), "failed": sum(r[1] not in (200, 304) for r in rows), "http_500": sum(r[1] == 500 for r in rows)}
        print(json.dumps(log["total"]), log["errors"])
        for m in "abcd":
            open(OUT + f".{m}.log", "w").write(sh("sh", "-c", f"docker logs {P}{m} 2>&1"))
        logs = {m: [x for x in sh("sh", "-c", f"docker logs {P}{m} 2>&1 | grep -c Traceback || true").split()] for m in "abcd"}
        log["tracebacks"] = logs
        print(logs)
    finally:
        json.dump(log, open(OUT, "w"), indent=1)
        if "--keep" not in sys.argv:
            clean()


if __name__ == "__main__":
    main()
