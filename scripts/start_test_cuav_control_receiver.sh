#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

exec python3 "${SCRIPT_DIR}/test_cuav_control_receiver.py" \
    --group 239.255.88.51 \
    --port 18003 \
    --iface-ip 192.168.1.112
