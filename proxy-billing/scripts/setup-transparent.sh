#!/usr/bin/env bash
# Transparent TCP redirect: VPN clients (wg0) -> redsocks -> local balancer -> upstream proxies
set -euo pipefail

WG_IFACE="${WG_IFACE:-wg0}"
WG_NET="${WG_NET:-10.66.66.0/24}"
REDSOCKS_PORT="${REDSOCKS_PORT:-12345}"
BALANCER_SOCKS="${BALANCER_SOCKS:-127.0.0.1:1080}"

echo "[*] Enabling IP forwarding"
sysctl -w net.ipv4.ip_forward=1 >/dev/null

# Clean previous rules (ignore errors)
iptables -t nat -D PREROUTING -i "$WG_IFACE" -p tcp -j REDSOCKS 2>/dev/null || true
iptables -t nat -F REDSOCKS 2>/dev/null || true
iptables -t nat -X REDSOCKS 2>/dev/null || true

iptables -t nat -N REDSOCKS
# Do not redirect traffic to private/local nets and the balancer itself
iptables -t nat -A REDSOCKS -d 0.0.0.0/8 -j RETURN
iptables -t nat -A REDSOCKS -d 10.0.0.0/8 -j RETURN
iptables -t nat -A REDSOCKS -d 127.0.0.0/8 -j RETURN
iptables -t nat -A REDSOCKS -d 169.254.0.0/16 -j RETURN
iptables -t nat -A REDSOCKS -d 172.16.0.0/12 -j RETURN
iptables -t nat -A REDSOCKS -d 192.168.0.0/16 -j RETURN
iptables -t nat -A REDSOCKS -d 224.0.0.0/4 -j RETURN
iptables -t nat -A REDSOCKS -d 240.0.0.0/4 -j RETURN
iptables -t nat -A REDSOCKS -p tcp -j REDIRECT --to-ports "$REDSOCKS_PORT"

iptables -t nat -A PREROUTING -i "$WG_IFACE" -p tcp -j REDSOCKS

# Allow DNS from VPN (UDP) via MASQUERADE on default uplink
UPLINK=$(ip route show default | awk '/default/ {print $5; exit}')
if [[ -n "${UPLINK:-}" ]]; then
  iptables -t nat -C POSTROUTING -s "$WG_NET" -o "$UPLINK" -p udp --dport 53 -j MASQUERADE 2>/dev/null \
    || iptables -t nat -A POSTROUTING -s "$WG_NET" -o "$UPLINK" -p udp --dport 53 -j MASQUERADE
fi

echo "[+] Transparent redirect active on $WG_IFACE -> redsocks:$REDSOCKS_PORT -> $BALANCER_SOCKS"
