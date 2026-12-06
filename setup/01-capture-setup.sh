#!/usr/bin/env bash
# ONE-TIME, iPhone-only friendly: install mitmproxy on the VPS, start it in the
# background in WireGuard mode, and give a private Safari link to download the
# WireGuard settings onto the iPhone. Run as root on the VPS.
# When the capture is done: bash setup/03-finish-capture.sh
set -euo pipefail
export PATH="$PATH:/root/.local/bin"

apt-get update -y
apt-get install -y pipx wireguard-tools python3
pipx install mitmproxy >/dev/null 2>&1 || pipx upgrade mitmproxy

IP=$(curl -s https://ifconfig.me)
SECRET=$(head -c 64 /dev/urandom | tr -dc 'A-Za-z0-9' | head -c 24)
mkdir -p /root/capture /root/.mitmproxy "/root/capture/share/$SECRET"

# WireGuard keys for mitmproxy (server) and the iPhone (client).
SERVER_KEY=$(wg genkey)
CLIENT_KEY=$(wg genkey)
SERVER_PUB=$(echo "$SERVER_KEY" | wg pubkey)
cat > /root/.mitmproxy/wireguard.conf <<EOF
{"server_key": "$SERVER_KEY", "client_key": "$CLIENT_KEY"}
EOF
cat > "/root/capture/share/$SECRET/lifetime-capture.conf" <<EOF
[Interface]
PrivateKey = $CLIENT_KEY
Address = 10.0.0.1/32
DNS = 10.0.0.53

[Peer]
PublicKey = $SERVER_PUB
AllowedIPs = 0.0.0.0/0
Endpoint = $IP:51820
EOF
echo "$SECRET" > /root/capture/share.secret

if ufw status | grep -q "Status: active"; then
  ufw allow 51820/udp
  ufw allow 8000/tcp
fi

# Private download link (served from a random secret folder only).
nohup python3 -m http.server 8000 --directory /root/capture/share >/root/capture/share.log 2>&1 &
echo $! > /root/capture/share.pid

# mitmproxy in the background, quiet (so the web Console isn't flooded).
nohup mitmdump -q --mode "wireguard:/root/.mitmproxy/wireguard.conf" \
  -w /root/capture/capture.flows >/root/capture/mitm.log 2>&1 &
echo $! > /root/capture/mitm.pid
sleep 3

echo
echo "================================================================"
echo " READY. On your iPhone, in Safari, open:"
echo
echo "   http://$IP:8000/$SECRET/lifetime-capture.conf"
echo
echo " Then follow the iPhone steps Claude gave you."
echo " When done, run:  bash setup/03-finish-capture.sh"
echo "================================================================"
