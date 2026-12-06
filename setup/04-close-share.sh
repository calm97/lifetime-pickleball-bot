#!/usr/bin/env bash
# Shut the private download link and remove the shared files.
set -euo pipefail
if [ -f /root/capture/share.pid ]; then
  kill "$(cat /root/capture/share.pid)" 2>/dev/null || true
  rm -f /root/capture/share.pid
fi
rm -rf /root/capture/share /root/capture/share.secret
if ufw status | grep -q "Status: active"; then
  ufw delete allow 8000/tcp || true
fi
echo "Download link closed."
