#!/usr/bin/env bash
# Starts Inkling on an Ubuntu server, or updates it. Safe to run again.
set -euo pipefail
cd "$(dirname "$0")/.."

if ! command -v docker >/dev/null; then
  echo "Installing Docker..."
  curl -fsSL https://get.docker.com -o /tmp/get-docker.sh
  sudo sh /tmp/get-docker.sh
fi

if [ ! -f .env ]; then
  read -rp "Web address, such as inkling.example.com: " address
  read -rsp "Groq API key (it stays hidden while you paste it): " key
  echo
  if [[ ! $address =~ ^[A-Za-z0-9.-]+$ || ! $key =~ ^[A-Za-z0-9_-]+$ ]]; then
    echo "The address should have no https:// or slashes, and the key no spaces. Try again."
    exit 1
  fi
  # Only this user can read the file.
  (
    umask 077
    cat >.env <<EOF
GROQ_API_KEY=$key
SITE_ADDRESS=$address
COMPOSE_FILE=docker-compose.yml:server/docker-compose.yml
EOF
  )
fi

sudo docker compose up -d --build --remove-orphans
# So it reads its settings file again, in case an update changed it.
sudo docker compose restart caddy
# Each update leaves the previous version behind, which would slowly fill the disk.
sudo docker image prune -f >/dev/null
sudo docker builder prune -f --keep-storage 5GB >/dev/null || true

echo "Waiting for Inkling to start. The first time takes a few minutes..."
for _ in $(seq 60); do
  state=$(sudo docker inspect -f '{{.State.Health.Status}}' "$(sudo docker compose ps -q studyson)")
  if [ "$state" = healthy ]; then
    echo "Inkling is running: https://$(sed -n 's/^SITE_ADDRESS=//p' .env)"
    exit 0
  fi
  sleep 10
done
echo "It hasn't started yet. See what it says with: sudo docker compose logs studyson"
exit 1
