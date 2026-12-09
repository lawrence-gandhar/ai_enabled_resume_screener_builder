#!/bin/sh
# Self-signed HTTPS certificate for the test portal: browsers only allow camera and screen share on https.
# Usage: scripts/portal_cert.sh 192.168.9.198   (re-run if the address changes; use a real certificate in production)
set -e
ip="${1:?usage: portal_cert.sh <this computer's IP or host name>}"
mkdir -p certs
case "$ip" in *[!0-9.]*) san="DNS:$ip" ;; *) san="IP:$ip" ;; esac
openssl req -x509 -newkey rsa:2048 -nodes -days 825 -subj "/CN=$ip" -addext "subjectAltName=$san" \
  -keyout certs/portal.key -out certs/portal.crt
chmod 644 certs/portal.key  # the container's app user must read it; certs/ is not committed
