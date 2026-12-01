#!/usr/bin/env bash
# Copy the Porchlight code from the laptop to the Pi (~/porchlight).
# Run from the "Final Project" folder: bash deploy.sh [host]
set -euo pipefail
HOST="${1:-pi@pablo98pi.local}"
cd "$(dirname "$0")"
tar --exclude='__pycache__' -czf - porchlight tests requirements-pi.txt setup_pi.sh \
    porchlight-screen.service | ssh "$HOST" 'mkdir -p ~/porchlight && tar -xzf - -C ~/porchlight'
echo "deployed to $HOST:~/porchlight"
