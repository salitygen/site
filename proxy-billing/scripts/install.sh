#!/usr/bin/env bash
# Install ProxyBilling on Debian 13 (Trixie) / Debian 12+
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Запустите от root: sudo bash scripts/install.sh"
  exit 1
fi

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
INSTALL_DIR="${INSTALL_DIR:-/opt/proxy-billing}"
DATA_DIR="${DATA_DIR:-/var/lib/proxy-billing}"
PUBLIC_IP="${PUBLIC_IP:-}"

echo "==> ProxyBilling installer"
echo "    source: $ROOT_DIR"
echo "    target: $INSTALL_DIR"

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y \
  python3 python3-venv python3-pip \
  wireguard wireguard-tools \
  iptables iproute2 \
  redsocks \
  nginx \
  curl ca-certificates

mkdir -p "$INSTALL_DIR" "$DATA_DIR" /etc/proxy-billing /etc/wireguard

rsync -a --delete \
  --exclude 'venv' \
  --exclude '__pycache__' \
  --exclude '*.db' \
  --exclude '.env' \
  "$ROOT_DIR/" "$INSTALL_DIR/"

python3 -m venv "$INSTALL_DIR/venv"
"$INSTALL_DIR/venv/bin/pip" install --upgrade pip
"$INSTALL_DIR/venv/bin/pip" install -r "$INSTALL_DIR/backend/requirements.txt"

if [[ -z "$PUBLIC_IP" ]]; then
  PUBLIC_IP="$(curl -4 -s --max-time 5 ifconfig.me || true)"
fi
if [[ -z "$PUBLIC_IP" ]]; then
  PUBLIC_IP="YOUR_PUBLIC_IP"
  echo "!! Не удалось определить публичный IP. Укажите WG_PUBLIC_ENDPOINT в /etc/proxy-billing/env"
fi

if [[ ! -f /etc/proxy-billing/env ]]; then
  SECRET="$(openssl rand -hex 32)"
  PASS="$(openssl rand -base64 12)"
  cat > /etc/proxy-billing/env <<EOF
SECRET_KEY=$SECRET
ADMIN_USERNAME=admin
ADMIN_PASSWORD=$PASS
DRY_RUN=false
WG_PUBLIC_ENDPOINT=$PUBLIC_IP
WG_INTERFACE=wg0
WG_LISTEN_PORT=51820
WG_NETWORK=10.66.66.0/24
WG_SERVER_IP=10.66.66.1
DATABASE_URL=sqlite+aiosqlite:////var/lib/proxy-billing/billing.db
DATA_DIR=/var/lib/proxy-billing
BALANCER_CONFIG_PATH=/var/lib/proxy-billing/proxies.json
BALANCER_STATE_PATH=/var/lib/proxy-billing/balancer_state.json
BALANCER_LISTEN_HOST=127.0.0.1
SHAPER_IFACE=wg0
EOF
  chmod 600 /etc/proxy-billing/env
  echo "==> Создан /etc/proxy-billing/env"
  echo "    admin / $PASS"
  echo "$PASS" > "$DATA_DIR/admin_password.txt"
  chmod 600 "$DATA_DIR/admin_password.txt"
fi

# Initial empty balancer config
if [[ ! -f "$DATA_DIR/proxies.json" ]]; then
  cat > "$DATA_DIR/proxies.json" <<'EOF'
{
  "listen_host": "127.0.0.1",
  "listen_port": 1080,
  "http_port": 8080,
  "proxies": []
}
EOF
fi

install -m 644 "$INSTALL_DIR/deploy/redsocks.conf" /etc/redsocks.conf
install -m 644 "$INSTALL_DIR/deploy/proxy-billing.service" /etc/systemd/system/proxy-billing.service
install -m 644 "$INSTALL_DIR/deploy/proxy-balancer.service" /etc/systemd/system/proxy-balancer.service
install -m 644 "$INSTALL_DIR/deploy/nginx-proxy-billing.conf" /etc/nginx/sites-available/proxy-billing
ln -sfn /etc/nginx/sites-available/proxy-billing /etc/nginx/sites-enabled/proxy-billing
rm -f /etc/nginx/sites-enabled/default

# IP forwarding persistent
mkdir -p /etc/sysctl.d
echo 'net.ipv4.ip_forward=1' > /etc/sysctl.d/99-proxy-billing.conf
sysctl --system >/dev/null || sysctl -w net.ipv4.ip_forward=1

# Transparent routing helper unit
cat > /etc/systemd/system/proxy-transparent.service <<EOF
[Unit]
Description=ProxyBilling transparent TCP redirect
After=network-online.target wg-quick@wg0.service proxy-balancer.service redsocks.service
Wants=network-online.target

[Service]
Type=oneshot
RemainAfterExit=yes
EnvironmentFile=-/etc/proxy-billing/env
ExecStart=/bin/bash $INSTALL_DIR/scripts/setup-transparent.sh
ExecStop=/bin/bash -c 'iptables -t nat -D PREROUTING -i wg0 -p tcp -j REDSOCKS 2>/dev/null || true; iptables -t nat -F REDSOCKS 2>/dev/null || true; iptables -t nat -X REDSOCKS 2>/dev/null || true'

[Install]
WantedBy=multi-user.target
EOF

chmod +x "$INSTALL_DIR/scripts/"*.sh

systemctl daemon-reload
systemctl enable --now redsocks.service
systemctl enable --now proxy-balancer.service
systemctl enable --now proxy-billing.service
systemctl enable proxy-transparent.service
systemctl restart nginx

# Generate server WireGuard keys via API sync on first user create;
# create a minimal wg0 so interface exists
if [[ ! -f /etc/wireguard/wg0.conf ]]; then
  umask 077
  if command -v wg >/dev/null; then
    wg genkey | tee "$DATA_DIR/server_private.key" | wg pubkey > "$DATA_DIR/server_public.key"
    PRIV="$(cat "$DATA_DIR/server_private.key")"
    cat > /etc/wireguard/wg0.conf <<EOF
[Interface]
Address = 10.66.66.1/24
ListenPort = 51820
PrivateKey = $PRIV
SaveConfig = false
PostUp = iptables -A FORWARD -i wg0 -j ACCEPT; iptables -A FORWARD -o wg0 -j ACCEPT
PostDown = iptables -D FORWARD -i wg0 -j ACCEPT; iptables -D FORWARD -o wg0 -j ACCEPT
EOF
    systemctl enable --now wg-quick@wg0 || true
  fi
fi

systemctl start proxy-transparent.service || true

echo
echo "============================================"
echo " ProxyBilling установлен"
echo " Панель:  http://$PUBLIC_IP/"
echo " Логин:   admin"
echo " Пароль:  $(grep ADMIN_PASSWORD /etc/proxy-billing/env | cut -d= -f2-)"
echo " WG порт: UDP 51820 (откройте в firewall)"
echo "============================================"
echo "1) Добавьте upstream-прокси в панели"
echo "2) Создайте VPN-пользователя и скачайте .conf"
echo "3) Клиент подключается по WireGuard — TCP идёт через балансировщик"
echo
