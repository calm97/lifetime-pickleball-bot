#!/usr/bin/env bash
# After the capture: stop mitmproxy, write the REDACTED capture, delete the raw
# one (it holds his password/tokens), and give a private Safari link to the
# redacted file so it can be copied to Claude. Run as root on the VPS.
set -euo pipefail
export PATH="$PATH:/root/.local/bin"
cd "$(dirname "$0")"

if [ -f /root/capture/mitm.pid ]; then
  kill "$(cat /root/capture/mitm.pid)" 2>/dev/null || true
  rm -f /root/capture/mitm.pid
  sleep 2
fi

mitmdump -nq -r /root/capture/capture.flows -s export_capture.py

SECRET=$(cat /root/capture/share.secret)
rm -f "/root/capture/share/$SECRET/lifetime-capture.conf"
cp /root/capture/capture-redacted.json "/root/capture/share/$SECRET/capture-redacted.json"

# Delete everything sensitive from the capture.
rm -f /root/capture/capture.flows
rm -rf /root/.mitmproxy
if ufw status | grep -q "Status: active"; then
  ufw delete allow 51820/udp || true
fi

IP=$(curl -s https://ifconfig.me)
echo
echo "================================================================"
echo " Raw capture deleted. Redacted copy is at this private link:"
echo
echo "   http://$IP:8000/$SECRET/capture-redacted.json"
echo
echo " Open it in Safari, skim for anything private, then copy it to Claude."
echo " After Claude has it, run:  bash setup/04-close-share.sh"
echo "================================================================"
