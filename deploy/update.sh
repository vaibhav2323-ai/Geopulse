#!/bin/bash
# Brings a running GeoPulse server to a new version, tests it, and goes back by itself if a test fails.
#   sudo bash NEW_FOLDER/deploy/update.sh RUNNING_FOLDER     for example: git clone ... /opt/geopulse-new && sudo bash /opt/geopulse-new/deploy/update.sh /opt/geopulse
#   sudo bash /opt/geopulse/deploy/update.sh --back          go back to the version before the last update, with the database as it was then
#   sudo bash /opt/geopulse/deploy/update.sh --back --keep-data    go back, but keep what was stored since the update
# Settings (.env), certificates (deploy/ca) and all data stay. COMPOSE_FILE works as usual, for example for PostgreSQL.
set -euo pipefail
NEW=$(cd "$(dirname "$0")/.." && pwd); NOTE=.update
case "${1:-}" in --back) HERE=$NEW ;; "") echo "Name the folder of the running GeoPulse, or --back."; exit 1 ;; *) HERE=$(cd "$1" && pwd) ;; esac
OLD="$HERE.previous"; cd "$HERE"
say() { printf '\n== %s\n' "$*"; }
stop_with() { printf '\n%s\n' "$*" >&2; exit 1; }
dc() { docker compose --profile "${PROFILE:-public}" "$@"; }
[ -f .env ] || stop_with "There is no .env in $HERE, so this is not the folder of a running GeoPulse."
many() { n=$(dc ps -aq "$1" 2>/dev/null | wc -l); echo "$1=$((n > 0 ? n : 1))"; }
SCALE="--scale $(many api) --scale $(many worker)"          # as many servers and workers as run now
PG=; case "${COMPOSE_FILE:-}" in *postgres*) PG=1 ;; esac

backup() {      # prints the name of the new backup. Nothing is printed when it failed, so that an older one is never taken for it
  local newest='ls -1t /data/backups/geopulse_*.dump /data/backups/events_*.sqlite 2>/dev/null | head -n 1' before after
  before=$(dc exec -T backup sh -c "$newest")
  if [ -n "$PG" ]; then dc exec -T -e EVERY_HOURS=0 backup bash /pg_backup.sh; else dc exec -T backup python scripts/backup.py; fi >&2 || return 1
  after=$(dc exec -T backup sh -c "$newest"); [ "$after" != "$before" ] && echo "$after"
}

restore() {     # $1: backup of the main database; the private projects have theirs from the same minute
  say "Restoring the database from $1"
  halt
  if [ -n "$PG" ]; then
    dc run --rm --no-deps --entrypoint bash backup -c "export PGOPTIONS='-c client_min_messages=warning'; psql -qv ON_ERROR_STOP=1 -c 'DROP SCHEMA IF EXISTS geopulse CASCADE' && for s in \$(psql -Atc \"SELECT nspname FROM pg_namespace WHERE nspname LIKE 'geopulse\\_%'\"); do psql -qc \"DROP SCHEMA \\\"\$s\\\" CASCADE\"; done; pg_restore --no-owner --exit-on-error --clean --if-exists -d geopulse '$1'"
  else
    dc run --rm --no-deps --entrypoint python backup -c "
import shutil, sys
from pathlib import Path
main = Path('$1'); data = Path('/data'); stamp = main.stem.split('_', 1)[1]
def put(src, dst):
    for x in ('-wal', '-shm'): Path(str(dst) + x).unlink(missing_ok=True)
    shutil.copy2(src, str(dst) + '.new'); Path(str(dst) + '.new').replace(dst)
put(main, data / 'events.sqlite')
for p in sorted((data / 'projects').glob('PRJ-*')):
    old = sorted((data / 'backups' / p.name).glob('events_*.sqlite'))
    old = [f for f in old if f.stem.split('_', 1)[1] >= stamp][:1]
    if old: put(old[0], p / 'events.sqlite'); print('restored', p.name)
"
  fi
}

halt() {        # the website last, so that it is away for seconds only. Jobs that are running get their time to end
  dc rm -sf backup; dc stop worker; dc stop api
} >/dev/null 2>&1

start() {       # the proxy and the backup read their files from this folder; without a new start they would keep the files of the version that was here before
  # shellcheck disable=SC2086
  dc up -d --no-build $SCALE || return 1
  if dc config --services | grep -qx web; then dc up -d --no-build --no-deps --force-recreate web; fi
}

address() { [ -n "${API_PORT:-}" ] && echo "127.0.0.1:$API_PORT" || dc port api 8000 2>/dev/null | head -n 1; }      # with several servers Docker chooses the port

wait_ready() {
  for _ in $(seq 60); do curl -fsS "http://$(address)/api/health/ready" >/dev/null 2>&1 && return 0; sleep 3; done
  return 1
}

smoke() { GEOPULSE_SMOKE_PASSWORD="${GEOPULSE_SMOKE_PASSWORD:-$(sed -n 's/^GEOPULSE_ADMIN_PASSWORD=//p' .env)}" python3 scripts/smoke_test.py "http://$(address)" --user "$(sed -n 's/^GEOPULSE_ADMIN_USER=//p' .env | grep . || echo admin)" ${SMOKE_ARGS:-} "$@"; }

smoke_old() { smoke --only-sign-in </dev/null; }     # the running version, asked by the test of the new folder

go_back() {     # $1: 1 = also put the database back
  [ -d "$OLD" ] || stop_with "There is no earlier version beside this folder ($OLD)."
  B=$(sed -n 's/^BACKUP=//p' $NOTE 2>/dev/null || true)
  [ "$1" = 1 ] && [ -n "$B" ] && restore "$B"
  halt || true
  rm -rf "$HERE.failed"
  cd /; mv -T "$HERE" "$HERE.failed"; mv -T "$OLD" "$HERE"; cd "$HERE"
  start
  wait_ready || stop_with "The earlier version does not answer either. See: docker compose logs --tail 50 api"
  say "The earlier version runs again. The newer one is kept in $HERE.failed"
}

if [ "${1:-}" = --back ]; then
  if [ "${2:-}" = --keep-data ]; then go_back 0; else go_back 1; fi
  exit 0
fi

[ "$NEW" != "$HERE" ] || stop_with "The new version must be in another folder."
[ -f "$NEW/docker-compose.yml" ] || stop_with "$NEW is not a GeoPulse folder."
free_gb() { df --output=avail -BG / | tail -1 | tr -dc 0-9; }
if [ "$(free_gb)" -lt "${MIN_FREE_GB:-8}" ]; then      # leftovers of earlier builds. No image with a name, no container and no data is touched
  say "Little storage is free, so leftovers of earlier builds are removed"; { docker builder prune -af; docker image prune -f; } >/dev/null 2>&1 || true
fi
FREE=$(free_gb); [ "$FREE" -ge "${MIN_FREE_GB:-8}" ] || stop_with "Only $FREE GB of storage is free; the new images need about 8 GB."

say "Building the new version. The running one goes on working."
cp -p .env "$NEW/.env"; mkdir -p "$NEW/deploy/ca"; cp -p deploy/ca/* "$NEW/deploy/ca/" 2>/dev/null || true
if [ -z "${SKIP_BUILD:-}" ]; then (cd "$NEW" && dc build api); fi

say "Backup"
B=$(backup | tr -d '\r') || true; [ -n "$B" ] || stop_with "The backup failed. Nothing was changed."
echo "$B"

# The password in .env is the one of the first start. Somebody may have changed it since, and that must not look like a fault of the new version
SIGN_IN=; if ! (cd "$NEW" && smoke_old) >/dev/null 2>&1; then
  SIGN_IN=--no-sign-in; echo "The password in .env does not open the running version, so the tests after the update leave out everything behind the sign-in."
fi

say "Switching"
halt
rm -rf "$OLD"
cd /; mv -T "$HERE" "$OLD"; mv -T "$NEW" "$HERE"; cd "$HERE"
echo "BACKUP=$B" > $NOTE
start || { go_back 1; exit 1; }
if wait_ready && sleep "${SETTLE_S:-5}" && smoke $SIGN_IN; then
  say "The new version runs. To go back: sudo bash $HERE/deploy/update.sh --back"
else
  say "A test failed, so the earlier version comes back"
  go_back 1
  exit 1
fi
