#!/usr/bin/env bash
# IGIS Desk server: installs the RustDesk ID server (hbbs) and relay (hbbr)
# as systemd services on Ubuntu/Debian, opens the firewall ports and prints
# the address and key to put into igis/config.json.
#
#   curl -fsSL https://raw.githubusercontent.com/aignatov1889-lgtm/igis-desk/main/server/install.sh | sudo bash
#   (or: sudo bash install.sh [public-host-or-ip])
#
# Safe to run again: it updates the binaries and keeps the key.
set -euo pipefail

VERSION="${IGIS_SERVER_VERSION:-1.1.16}"
PREFIX=/opt/igis-desk-server
DATA=/var/lib/igis-desk-server
LOGS=/var/log/igis-desk-server

say()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31mОшибка:\033[0m %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "запустите от root: sudo bash install.sh"
command -v systemctl >/dev/null || die "нужен systemd (Ubuntu 22.04/24.04 или Debian 12)"

case "$(uname -m)" in
  x86_64|amd64)  ARCH=amd64 ;;
  aarch64|arm64) ARCH=arm64v8 ;;
  armv7l)        ARCH=armv7 ;;
  *) die "архитектура $(uname -m) не поддерживается" ;;
esac

say "Устанавливаю зависимости"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq curl unzip ca-certificates >/dev/null

HOST="${1:-}"
if [ -z "$HOST" ]; then
  HOST="$(curl -fsS --max-time 10 https://api.ipify.org || true)"
  [ -n "$HOST" ] || HOST="$(curl -fsS --max-time 10 https://ifconfig.me || true)"
  [ -n "$HOST" ] || HOST="$(hostname -I | awk '{print $1}')"
fi
[ -n "$HOST" ] || die "не удалось определить внешний IP; передайте его аргументом: sudo bash install.sh 1.2.3.4"
say "Адрес сервера: $HOST"

say "Скачиваю RustDesk Server $VERSION ($ARCH)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
curl -fL --retry 3 -o "$TMP/server.zip" \
  "https://github.com/rustdesk/rustdesk-server/releases/download/${VERSION}/rustdesk-server-linux-${ARCH}.zip"
unzip -q -o "$TMP/server.zip" -d "$TMP"
install -d "$PREFIX/bin" "$DATA" "$LOGS"
install -m 0755 "$TMP/$ARCH/hbbs" "$TMP/$ARCH/hbbr" "$PREFIX/bin/"
[ -f "$TMP/$ARCH/rustdesk-utils" ] && install -m 0755 "$TMP/$ARCH/rustdesk-utils" "$PREFIX/bin/" || true

id -u igisdesk >/dev/null 2>&1 || useradd --system --home "$DATA" --shell /usr/sbin/nologin igisdesk
chown -R igisdesk:igisdesk "$DATA" "$LOGS"

say "Создаю службы systemd"
# -k _ : only clients built with this server's key may connect.
cat > /etc/systemd/system/igis-desk-hbbr.service <<EOF
[Unit]
Description=IGIS Desk relay server (hbbr)
After=network-online.target
Wants=network-online.target

[Service]
User=igisdesk
WorkingDirectory=$DATA
ExecStart=$PREFIX/bin/hbbr -k _
Restart=always
RestartSec=5
LimitNOFILE=1000000
StandardOutput=append:$LOGS/hbbr.log
StandardError=append:$LOGS/hbbr.log

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/igis-desk-hbbs.service <<EOF
[Unit]
Description=IGIS Desk ID server (hbbs)
After=network-online.target igis-desk-hbbr.service
Wants=network-online.target

[Service]
User=igisdesk
WorkingDirectory=$DATA
ExecStart=$PREFIX/bin/hbbs -k _ -r $HOST:21117
Restart=always
RestartSec=5
LimitNOFILE=1000000
StandardOutput=append:$LOGS/hbbs.log
StandardError=append:$LOGS/hbbs.log

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/logrotate.d/igis-desk-server <<EOF
$LOGS/*.log {
  weekly
  rotate 4
  compress
  missingok
  notifempty
  copytruncate
}
EOF

systemctl daemon-reload
# hbbs creates the key pair on first start; hbbr reads the same files.
systemctl enable --now igis-desk-hbbs.service >/dev/null
for _ in $(seq 1 20); do [ -s "$DATA/id_ed25519.pub" ] && break; sleep 1; done
[ -s "$DATA/id_ed25519.pub" ] || die "ключ не появился, смотрите $LOGS/hbbs.log"
systemctl enable igis-desk-hbbr.service >/dev/null
systemctl restart igis-desk-hbbr.service igis-desk-hbbs.service

say "Открываю порты"
if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  ufw allow 21115:21119/tcp >/dev/null
  ufw allow 21116/udp >/dev/null
  echo "  ufw: открыты 21115-21119/tcp и 21116/udp"
else
  echo "  ufw выключен; если у провайдера есть свой файрвол, откройте там 21115-21119/tcp и 21116/udp"
fi

sleep 2
systemctl is-active --quiet igis-desk-hbbs.service || die "hbbs не запустился, смотрите $LOGS/hbbs.log"
systemctl is-active --quiet igis-desk-hbbr.service || die "hbbr не запустился, смотрите $LOGS/hbbr.log"

KEY="$(cat "$DATA/id_ed25519.pub")"
cat <<EOF

────────────────────────────────────────────────────────────
 Сервер IGIS Desk работает.

 Впишите в igis/config.json (или пришлите эти две строки):
   "serverIP": "$HOST",
   "key": "$KEY",

 Файл $DATA/id_ed25519 — секретный ключ сервера.
 Сохраните его копию: без него придётся пересобирать программу.
────────────────────────────────────────────────────────────
EOF
