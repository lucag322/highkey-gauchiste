#!/bin/sh
# Copy service.py to hemma and (re)start the container highkey-service. Usage (from the Mac): sh serveur/deploy.sh
# The API listens on the incus bridge only (10.196.242.1:8092): reached by hemma-app from the cerveau VM.
# Host network, like Home Assistant: a port published by Docker on the bridge address is refused from the VMs.
# Runs as luca with the labo's group, like etat.py there: the state stays writable on both sides.
set -e
cd "$(dirname "$0")"
SERVEUR="${SERVEUR:-hemma-ts}"
scp -q service.py "$SERVEUR:highkey/service.py"
ssh "$SERVEUR" 'sh -s' <<'REMOTE'
set -e
umask 077
mkdir -p ~/.config/highkey
printf 'APP_NOTIF_TOKEN=%s\n' "$(cat ~/.config/hemma/app.token)" > ~/.config/highkey/service.env
docker rm -f highkey-rappels highkey-service >/dev/null 2>&1 || true
docker run -d --name highkey-service --restart unless-stopped --user 1000:1001 --env-file ~/.config/highkey/service.env \
  --read-only --cap-drop ALL --security-opt no-new-privileges:true -e PYTHONDONTWRITEBYTECODE=1 -e HOME=/tmp -e TZ=Europe/Paris \
  --network host -e ADRESSE=10.196.242.1 -e PORT=8092 -v /srv/usb/highkey:/data -v ~/highkey/service.py:/app/service.py:ro \
  -v /usr/share/zoneinfo:/usr/share/zoneinfo:ro python:3.12-slim python3 -u /app/service.py >/dev/null
sleep 2
docker logs --tail 5 highkey-service
REMOTE
