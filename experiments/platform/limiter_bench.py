"""Is Redis worth a further server for the request limits?   limiter_bench.py REDIS_URL   (GEOPULSE_DATABASE_URL set)
The same fixed-window counter in PostgreSQL (as built in terramind_api.web.SharedLimiter) and in Redis, alone and with 16 callers."""
import sys, threading, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import redis
from terramind import event_store
from terramind_api.web import SharedLimiter

event_store.init_db()
r, s = redis.Redis.from_url(sys.argv[1]), SharedLimiter()
lua = r.register_script("local n=redis.call('INCR',KEYS[1]); if n==1 then redis.call('EXPIRE',KEYS[1],120) end; return n")
ways = {"PostgreSQL": lambda i: s.wait(("bench", i), 10**6, 60), "Redis": lambda i: lua(keys=[f"bench:{i}:{int(time.time() // 60)}"])}
for name, fn in ways.items():
    for n in (1, 16):
        ms, stop = [], time.time() + 4

        def work(i):
            while time.time() < stop:
                t = time.perf_counter()
                fn(i)
                ms.append((time.perf_counter() - t) * 1000)
        ts = [threading.Thread(target=work, args=(i,)) for i in range(n)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        ms.sort()
        print(f"{name:<11} {n:>2} callers  median {ms[len(ms) // 2]:.2f} ms  p95 {ms[int(.95 * len(ms))]:.2f} ms  {len(ms) / 4:.0f} per second")
