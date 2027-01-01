#!/bin/bash
# Writes one checked backup of the whole PostgreSQL database every EVERY_HOURS and keeps the last KEEP. EVERY_HOURS=0 writes one and ends.
# Which servers run now (gp_workers, gp_limits) is left out: after a restore these rows would look like servers that stopped.
# Restore: pg_restore --clean --if-exists --no-owner -d geopulse FILE
set -u -o pipefail
DIR=${BACKUP_DIR:-/data/backups}
mkdir -p "$DIR"
while true; do
  f="$DIR/geopulse_$(date -u +%Y%m%dT%H%M%SZ).dump"
  if pg_dump --format=custom --exclude-table-data='*.gp_workers' --exclude-table-data='*.gp_limits' --file="$f.part" && [ "$(pg_restore --list "$f.part" | grep -c "TABLE DATA geopulse tm_events")" -gt 0 ]; then      # not grep -q: it closes the pipe early, which pipefail takes for a failure
    mv "$f.part" "$f"
    echo "Backup written: $f ($(du -h "$f" | cut -f1))"
    ls -1t "$DIR"/geopulse_*.dump | tail -n +$((${KEEP:-7} + 1)) | xargs -r rm --
  else
    rm -f "$f.part"
    echo "Backup failed: $(date -u). Next try in 5 minutes." >&2
    [ "${EVERY_HOURS:-24}" = 0 ] && exit 1
    sleep 300
    continue
  fi
  [ "${EVERY_HOURS:-24}" = 0 ] && exit 0
  sleep $((${EVERY_HOURS:-24} * 3600))
done
