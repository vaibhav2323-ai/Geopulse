#!/bin/bash
# Installs GeoPulse on a fresh Ubuntu server and starts it. Run it in the unpacked project folder:   sudo bash deploy/server_setup.sh [domain]
# Without a domain it uses <public address>.sslip.io, a free name that always points to this server. It is safe to run it again.
set -euo pipefail
cd "$(dirname "$0")/.."
[ "$(id -u)" = 0 ] || { echo "Please start it with sudo."; exit 1; }
say() { printf '\n== %s\n' "$*"; }

say "Memory reserve (4 GB swap file)"
if ! swapon --show | grep -q .; then fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile && echo '/swapfile none swap sw 0 0' >> /etc/fstab; fi

say "Docker"
if ! docker compose version >/dev/null 2>&1; then
  if command -v cloud-init >/dev/null; then cloud-init status --wait >/dev/null || true; fi   # a new server is still updating itself
  APT="-o DPkg::Lock::Timeout=600"
  apt-get $APT update -q && apt-get $APT install -y -q ca-certificates curl
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  . /etc/os-release
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" > /etc/apt/sources.list.d/docker.list
  apt-get $APT update -q && apt-get $APT install -y -q docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi

say "Open ports 80 and 443 on the server itself"   # Oracle's Ubuntu images refuse everything except SSH
for p in 80 443; do iptables -C INPUT -p tcp --dport $p -j ACCEPT 2>/dev/null || iptables -I INPUT 1 -p tcp --dport $p -j ACCEPT; done
if [ -d /etc/iptables ]; then iptables-save | grep -v -i docker > /etc/iptables/rules.v4 || true; fi

say "Settings"
if [ ! -f .env ]; then
  D="${1:-}"
  if [ -z "$D" ]; then IP=$(curl -fsS4 https://checkip.amazonaws.com); D="${IP//./-}.sslip.io"; fi
  CPUS=$(nproc)
  # umask keeps the password file readable for root only
  ( umask 077; sed -e "s|^GEOPULSE_ADMIN_PASSWORD=.*|GEOPULSE_ADMIN_PASSWORD=$(openssl rand -hex 10)|" -e "s|^GEOPULSE_DOMAIN=.*|GEOPULSE_DOMAIN=$D|" \
    -e "s|^GEOPULSE_PUBLIC_URL=.*|GEOPULSE_PUBLIC_URL=https://$D|" -e "s|^LLM_THREADS=.*|LLM_THREADS=$CPUS|" -e "s|^TERRAMIND_JOB_WORKERS=.*|TERRAMIND_JOB_WORKERS=1|" .env.example > .env )
fi
D=$(sed -n 's/^GEOPULSE_DOMAIN=//p' .env)

say "Build and start (the first time takes up to an hour on a small server)"
docker compose --profile public up -d --build

say "Waiting for the app"
for _ in $(seq 60); do if curl -fsS http://127.0.0.1:8000/api/health >/dev/null 2>&1; then OK=1; break; fi; sleep 5; done
[ "${OK:-}" = 1 ] || { echo "The app did not start. Send the output of: sudo docker compose logs --tail 50 api"; exit 1; }
cat <<T

GeoPulse is running.
  Address:   https://$D
  Name:      $(sed -n 's/^GEOPULSE_ADMIN_USER=//p' .env)
  Password:  $(sed -n 's/^GEOPULSE_ADMIN_PASSWORD=//p' .env)
Write the password down and do not send it to anyone, also not in a chat.
If the address does not open, ports 80 and 443 are still closed in the firewall or network settings of your server provider.
The AI model is downloaded in the background (2.8 GB). Until then the AI pages say that it is not ready.
T
