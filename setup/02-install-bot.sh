#!/usr/bin/env bash
# Install the bot as an always-on service. Run as root from the unpacked folder:
#   cd lifetime-bot && bash setup/02-install-bot.sh
set -euo pipefail
SRC="$(cd "$(dirname "$0")/.." && pwd)"

apt-get update -y
apt-get install -y python3 tzdata

id lifetimebot >/dev/null 2>&1 || useradd --system --home /var/lib/lifetime-bot --shell /usr/sbin/nologin lifetimebot
mkdir -p /opt/lifetime-bot /etc/lifetime-bot /var/lib/lifetime-bot
cp -r "$SRC/bot" /opt/lifetime-bot/
[ -f /etc/lifetime-bot/config.json ] || cp "$SRC/config.example.json" /etc/lifetime-bot/config.json
chown -R lifetimebot: /var/lib/lifetime-bot

SECRETS=/etc/lifetime-bot/secrets.env
if [ ! -f "$SECRETS" ]; then
  echo
  read -rp "Life Time login email: " LT_USERNAME
  read -rsp "Life Time password (not shown): " LT_PASSWORD; echo
  umask 077
  cat > "$SECRETS" <<EOF
LT_USERNAME=$LT_USERNAME
LT_PASSWORD=$LT_PASSWORD
NTFY_TOPIC=lt-dumbo-pb-$(head -c 32 /dev/urandom | tr -dc 'a-z0-9' | head -c 12)
PAUSE_SECRET=$(head -c 64 /dev/urandom | tr -dc 'A-Za-z0-9' | head -c 32)
EOF
  chown root:lifetimebot "$SECRETS"
  chmod 640 "$SECRETS"
fi

cat > /etc/systemd/system/lifetime-bot.service <<'EOF'
[Unit]
Description=Life Time pickleball booking bot
After=network-online.target
Wants=network-online.target

[Service]
User=lifetimebot
WorkingDirectory=/opt/lifetime-bot
ExecStart=/usr/bin/python3 -m bot.main --config /etc/lifetime-bot/config.json --env /etc/lifetime-bot/secrets.env --state-dir /var/lib/lifetime-bot
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

# Accurate clock matters: booking fires to the second.
timedatectl set-ntp true || true

if ufw status | grep -q "Status: active"; then ufw allow 8080/tcp; fi

systemctl daemon-reload
systemctl enable --now lifetime-bot

# shellcheck disable=SC1090
source "$SECRETS"
IP=$(curl -s https://ifconfig.me)
echo
echo "================ DONE ================"
echo "ntfy topic for his iPhone:  $NTFY_TOPIC"
echo "Pause/Resume link:          http://$IP:8080/$PAUSE_SECRET/"
echo "Watch the bot:              journalctl -u lifetime-bot -f"
echo "Send these two to him privately. Don't post them anywhere."
