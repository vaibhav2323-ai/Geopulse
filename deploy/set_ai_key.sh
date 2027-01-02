#!/bin/bash
# Connects a hosted AI service to a running GeoPulse server, changes its key, or switches it off. The key is typed here and is never shown.
#   sudo bash deploy/set_ai_key.sh              asks for the key of Groq
#   sudo bash deploy/set_ai_key.sh gemini       another service: groq, gemini or openrouter
#   sudo bash deploy/set_ai_key.sh off          only the AI on this server is used again
# The key goes into the file .env of this folder, which only root can read. Nothing else of .env changes.
set -euo pipefail
cd "$(dirname "$0")/.."
WHICH="${1:-groq}"; FILE="${ENV_FILE:-.env}"
[ -f "$FILE" ] || { echo "There is no .env here, so this is not the folder of a running GeoPulse."; exit 1; }
case "$WHICH" in
  groq) URL=https://api.groq.com/openai/v1/models ;;
  gemini) URL=https://generativelanguage.googleapis.com/v1beta/openai/models ;;
  openrouter) URL=https://openrouter.ai/api/v1/key ;;
  off) URL= ;;
  *) echo "Use groq, gemini, openrouter or off."; exit 1 ;;
esac
KEY=
if [ "$WHICH" != off ]; then
  read -rsp "Paste the key of $WHICH and press Enter (it stays invisible): " KEY; echo
  KEY=$(printf %s "$KEY" | tr -d '[:space:]')
  [[ "$KEY" =~ ^[A-Za-z0-9._-]{20,300}$ ]] || { echo "This does not look like a key. Nothing was changed."; exit 1; }
  # the key goes to curl through a pipe, so that it is not in the list of running programs
  CODE=$(printf 'header = "Authorization: Bearer %s"\n' "$KEY" | curl -sS -m 20 -o /dev/null -w '%{http_code}' -K - "$URL" || true)
  case "$CODE" in
    200) echo "The service accepts the key." ;;
    400|401|403) echo "The service refuses this key ($CODE). Nothing was changed."; exit 1 ;;
    *) echo "The service could not be asked now ($CODE). The key is stored without a test." ;;
  esac
fi
umask 077
T=$(mktemp "$FILE.XXXXXX"); trap 'rm -f "$T"' EXIT
grep -vE '^GEOPULSE_AI_(PROVIDER|KEY)=' "$FILE" > "$T" || true
[ -z "$(tail -c1 "$T")" ] || echo >> "$T"
[ "$WHICH" = off ] || printf 'GEOPULSE_AI_PROVIDER=%s\nGEOPULSE_AI_KEY=%s\n' "$WHICH" "$KEY" >> "$T"
mv "$T" "$FILE"
if [ -z "${NO_RESTART:-}" ]; then docker compose --profile "${PROFILE:-public}" up -d --no-build --no-deps --force-recreate api worker; fi
[ "$WHICH" = off ] && echo "The hosted AI is off." || echo "Done. GeoPulse is back in about a minute. System health shows the line AI service."
