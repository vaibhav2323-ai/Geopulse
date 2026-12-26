#!/bin/bash
# Puts GeoPulse on a Google Cloud server. Made for Google Cloud Shell (https://shell.cloud.google.com), also on a phone.
#   bash deploy/google_cloud.sh          create the server and install GeoPulse; run it again to go on after a lost connection
#   bash deploy/google_cloud.sh stop     switch the server off to save credit (data stays)
#   bash deploy/google_cloud.sh start    switch it on again, same address
#   bash deploy/google_cloud.sh status   show state and address
#   bash deploy/google_cloud.sh login    show the address, name and password
# It never upgrades the account and creates one server with 4 processors and 16 GB memory, one 60 GB disk and one fixed address.
set -euo pipefail
cd "$(dirname "$0")/.."
NAME=geopulse
MACHINE="${GEOPULSE_MACHINE:-e2-standard-4}"
ZONES="${GEOPULSE_ZONES:-us-central1-a us-central1-b us-central1-c us-central1-f}"   # one region, because the address belongs to it
REGION="${ZONES%% *}"; REGION="${REGION%-*}"
say() { printf '\n== %s\n' "$*"; }
stop_with() { printf '\n%s\n' "$*" >&2; exit 1; }
g() { gcloud --quiet "$@"; }

command -v gcloud >/dev/null || stop_with "Please run this in Google Cloud Shell: https://shell.cloud.google.com"
P="${GOOGLE_CLOUD_PROJECT:-$(g config get-value project 2>/dev/null || true)}"
if [ -z "$P" ] || [ "$P" = "(unset)" ]; then P=$(g projects list --filter=lifecycleState:ACTIVE --format='value(projectId)' --limit=1); fi
[ -n "$P" ] || stop_with "There is no Google Cloud project yet. Open https://console.cloud.google.com/projectcreate, create one, then run this again."
export CLOUDSDK_CORE_PROJECT="$P"

server() { g compute instances list --filter="name=$NAME" --format="value($1)"; }
on_server() { g compute ssh "$NAME" --zone "$ZONE" --command "$1" -- -o ServerAliveInterval=15 -o ConnectTimeout=15; }
address() { g compute addresses describe "$NAME" --region "$REGION" --format='value(address)'; }
wait_ssh() {
  for _ in $(seq 20); do on_server true >/dev/null 2>&1 && return 0; sleep 10; done
  stop_with "The server does not answer yet. Wait two minutes and run the same command again."
}
show_login() {
  on_server "sudo sed -n -e 's/^GEOPULSE_PUBLIC_URL=/  Address:   /p' -e 's/^GEOPULSE_ADMIN_USER=/  Name:      /p' -e 's/^GEOPULSE_ADMIN_PASSWORD=/  Password:  /p' /opt/geopulse/.env"
  echo "Write the password down and do not send it to anyone, also not in a chat."
}

CMD="${1:-install}"
case "$CMD" in install|stop|start|status|login) ;; *) stop_with "Unknown command: $CMD. Use stop, start, status, login or nothing." ;; esac
if [ "$CMD" = install ]; then
  say "Project $P"
  [ "$(g billing projects describe "$P" --format='value(billingEnabled)' 2>/dev/null)" = True ] ||
    stop_with "This project is not connected to your free credit. Open https://console.cloud.google.com/billing/linkedaccount?project=$P and choose your free trial billing account, then run this again."
  say "Switching on the server service (up to two minutes)"
  g services enable compute.googleapis.com
fi
ZONE=$(server 'zone.basename()')
if [ "$CMD" != install ]; then
  [ -n "$ZONE" ] || stop_with "There is no GeoPulse server in project $P."
  case "$CMD" in
    stop) g compute instances stop "$NAME" --zone "$ZONE"; echo "The server is off. Your data is kept. The disk and the address still use a little credit." ;;
    start) g compute instances start "$NAME" --zone "$ZONE"; echo "The server is on. GeoPulse needs about three minutes: https://$(address | tr . -).sslip.io" ;;
    status) echo "Server: $(server status)"; echo "Address: https://$(address | tr . -).sslip.io" ;;
    login) show_login ;;
  esac
  exit 0
fi

say "Fixed address"
g compute addresses describe "$NAME" --region "$REGION" >/dev/null 2>&1 || g compute addresses create "$NAME" --region "$REGION"
IP=$(address); DOMAIN="${IP//./-}.sslip.io"

say "Open the web ports 80 and 443 for this server"
g compute firewall-rules describe "$NAME-web" >/dev/null 2>&1 ||
  g compute firewall-rules create "$NAME-web" --network default --direction INGRESS --allow tcp:80,tcp:443 --target-tags "$NAME" --source-ranges 0.0.0.0/0

if [ -z "$ZONE" ]; then
  say "Creating the server ($MACHINE)"
  for Z in $ZONES; do
    if g compute instances create "$NAME" --zone "$Z" --machine-type "$MACHINE" --image-family ubuntu-2404-lts-amd64 --image-project ubuntu-os-cloud \
      --boot-disk-size 60GB --boot-disk-type pd-balanced --address "$IP" --tags "$NAME" --no-service-account --no-scopes; then ZONE=$Z; break; fi
    echo "Not possible in $Z, trying the next place."
  done
  [ -n "$ZONE" ] || stop_with "Google did not give a server. Send the last error message above to get help."
elif [ "$(server status)" != RUNNING ]; then
  say "Switching the server on"; g compute instances start "$NAME" --zone "$ZONE"
fi

say "Connecting (the first time takes a minute)"
wait_ssh
if ! on_server 'test -f /opt/geopulse/deploy/server_setup.sh' >/dev/null 2>&1; then
  say "Copying GeoPulse to the server"
  T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
  tar czf "$T/geopulse.tar.gz" --exclude=./.env --exclude=./.git --exclude=./data --exclude=node_modules .
  g compute scp "$T/geopulse.tar.gz" "$NAME:/tmp/geopulse.tar.gz" --zone "$ZONE"
  on_server 'set -e; sudo rm -rf /opt/geopulse.new; sudo mkdir -p /opt/geopulse.new; sudo tar xzf /tmp/geopulse.tar.gz -C /opt/geopulse.new --no-same-owner; sudo mv -T /opt/geopulse.new /opt/geopulse; rm /tmp/geopulse.tar.gz'
fi

# The installation runs as a service on the server, so it goes on when the phone or Cloud Shell disconnects.
STATE='if sudo test -f /root/geopulse-setup.ok; then echo READY; elif systemctl is-active -q geopulse-setup; then echo RUNNING; elif sudo test -f /root/geopulse-setup.log; then echo FAILED; else echo NEW; fi'
say "Installing (20 to 60 minutes). You can close this page; run the same command again later to see the result."
STARTED=
while :; do
  S=$(on_server "$STATE" 2>/dev/null | tail -n 1) || S=""
  case "$S" in
    READY) break ;;
    NEW|FAILED)
      if [ -n "$STARTED" ]; then
        on_server "sudo tail -n 25 /root/geopulse-setup.log | grep -v -i password" || true
        stop_with "The installation stopped. Send the lines above to get help, then run the same command again."
      fi
      on_server "sudo systemd-run --quiet --collect --unit=geopulse-setup --setenv=HOME=/root bash -c 'umask 077; exec >/root/geopulse-setup.log 2>&1; umask 022; bash /opt/geopulse/deploy/server_setup.sh $DOMAIN && touch /root/geopulse-setup.ok'"
      STARTED=1 ;;
  esac
  printf '%s  still working\n' "$(date +%H:%M)"; sleep "${GEOPULSE_WAIT:-30}"
done

say "GeoPulse is online"
show_login
echo "The AI model (2.8 GB) may need some more minutes. To save credit when nobody uses the site: bash deploy/google_cloud.sh stop"
