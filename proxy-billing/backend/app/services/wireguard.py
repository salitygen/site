"""WireGuard peer management."""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import shutil
from pathlib import Path

from app.core.config import settings

log = logging.getLogger(__name__)


async def _run(cmd: list[str]) -> tuple[int, str, str]:
    if settings.dry_run:
        log.info("[dry-run] %s", " ".join(cmd))
        return 0, "", ""
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await proc.communicate()
    return proc.returncode or 0, out.decode(), err.decode()


def _ensure_dirs() -> None:
    settings.wg_clients_dir.mkdir(parents=True, exist_ok=True)
    settings.data_dir.mkdir(parents=True, exist_ok=True)


async def gen_keypair() -> tuple[str, str]:
    """Return (private_key, public_key)."""
    if settings.dry_run or not shutil.which("wg"):
        # Deterministic-looking fake keys for development
        import base64
        import os

        priv = base64.b64encode(os.urandom(32)).decode()
        pub = base64.b64encode(os.urandom(32)).decode()
        return priv, pub

    code, priv, err = await _run(["wg", "genkey"])
    if code != 0:
        raise RuntimeError(f"wg genkey failed: {err}")
    priv = priv.strip()
    proc = await asyncio.create_subprocess_exec(
        "wg",
        "pubkey",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await proc.communicate(priv.encode())
    if proc.returncode:
        raise RuntimeError(f"wg pubkey failed: {err.decode()}")
    return priv, out.decode().strip()


async def gen_psk() -> str:
    if settings.dry_run or not shutil.which("wg"):
        import base64
        import os

        return base64.b64encode(os.urandom(32)).decode()
    code, out, err = await _run(["wg", "genpsk"])
    if code != 0:
        raise RuntimeError(err)
    return out.strip()


def next_client_ip(used_ips: set[str]) -> str:
    net = ipaddress.ip_network(settings.wg_network, strict=False)
    server = ipaddress.ip_address(settings.wg_server_ip)
    for host in net.hosts():
        if host == server:
            continue
        ip = str(host)
        if ip not in used_ips:
            return ip
    raise RuntimeError("VPN subnet exhausted")


def render_client_config(private_key: str, address: str, server_public_key: str, psk: str | None = None) -> str:
    psk_line = f"PresharedKey = {psk}\n" if psk else ""
    return (
        f"[Interface]\n"
        f"PrivateKey = {private_key}\n"
        f"Address = {address}/32\n"
        f"DNS = {settings.wg_dns}\n"
        f"\n"
        f"[Peer]\n"
        f"PublicKey = {server_public_key}\n"
        f"{psk_line}"
        f"Endpoint = {settings.wg_public_endpoint}:{settings.wg_listen_port}\n"
        f"AllowedIPs = 0.0.0.0/0, ::/0\n"
        f"PersistentKeepalive = 25\n"
    )


def render_server_config(
    server_private_key: str,
    peers: list[dict],
) -> str:
    """peers: [{public_key, vpn_ip, psk?, enabled}]"""
    lines = [
        "[Interface]",
        f"Address = {settings.wg_server_ip}/24",
        f"ListenPort = {settings.wg_listen_port}",
        f"PrivateKey = {server_private_key}",
        "SaveConfig = false",
        "",
        "# Forward only — TCP egress goes via redsocks -> local balancer -> upstream proxies",
        f"PostUp = iptables -A FORWARD -i {settings.wg_interface} -j ACCEPT; "
        f"iptables -A FORWARD -o {settings.wg_interface} -j ACCEPT; "
        f"systemctl start proxy-transparent.service || true",
        f"PostDown = iptables -D FORWARD -i {settings.wg_interface} -j ACCEPT; "
        f"iptables -D FORWARD -o {settings.wg_interface} -j ACCEPT || true",
        "",
    ]
    for p in peers:
        if not p.get("enabled", True):
            continue
        lines.append("[Peer]")
        lines.append(f"# {p.get('username', '')}")
        lines.append(f"PublicKey = {p['public_key']}")
        if p.get("preshared_key"):
            lines.append(f"PresharedKey = {p['preshared_key']}")
        lines.append(f"AllowedIPs = {p['vpn_ip']}/32")
        lines.append("")
    return "\n".join(lines) + "\n"


async def get_or_create_server_keys() -> tuple[str, str]:
    _ensure_dirs()
    key_file = settings.data_dir / "server_private.key"
    pub_file = settings.data_dir / "server_public.key"
    if key_file.exists() and pub_file.exists():
        return key_file.read_text().strip(), pub_file.read_text().strip()
    priv, pub = await gen_keypair()
    key_file.write_text(priv + "\n")
    pub_file.write_text(pub + "\n")
    key_file.chmod(0o600)
    return priv, pub


async def sync_wireguard(peers: list[dict]) -> None:
    """Rewrite wg config and reload interface."""
    _ensure_dirs()
    priv, _pub = await get_or_create_server_keys()
    conf = render_server_config(priv, peers)
    conf_path = settings.wg_config_path
    if settings.dry_run:
        dry = settings.data_dir / "wg0.conf.dry"
        dry.parent.mkdir(parents=True, exist_ok=True)
        dry.write_text(conf)
        log.info("[dry-run] wrote %s", dry)
        return

    conf_path.parent.mkdir(parents=True, exist_ok=True)
    conf_path.write_text(conf)
    conf_path.chmod(0o600)

    # Try live sync without full restart
    code, _, _ = await _run(["wg", "show", settings.wg_interface])
    if code == 0:
        # syncconf needs a stripped config sometimes; use wg-quick strip if available
        code2, stripped, err = await _run(["wg-quick", "strip", settings.wg_interface])
        if code2 == 0 and stripped:
            tmp = settings.data_dir / "wg0.sync.conf"
            # Better: write peers via wg set
            await _apply_peers_live(peers)
        else:
            await _run(["systemctl", "reload", f"wg-quick@{settings.wg_interface}"])
            if code2 != 0:
                await _run(["wg-quick", "down", settings.wg_interface])
                await _run(["wg-quick", "up", settings.wg_interface])
    else:
        await _run(["wg-quick", "up", settings.wg_interface])


async def _apply_peers_live(peers: list[dict]) -> None:
    """Add/update peers on running interface."""
    code, out, _ = await _run(["wg", "show", settings.wg_interface, "peers"])
    current = set(out.split()) if code == 0 else set()
    desired = {p["public_key"] for p in peers if p.get("enabled", True)}

    for pk in current - desired:
        await _run(["wg", "set", settings.wg_interface, "peer", pk, "remove"])

    for p in peers:
        if not p.get("enabled", True):
            continue
        args = [
            "wg",
            "set",
            settings.wg_interface,
            "peer",
            p["public_key"],
            "allowed-ips",
            f"{p['vpn_ip']}/32",
        ]
        if p.get("preshared_key"):
            # wg set needs psk via file
            psk_file = settings.data_dir / f"psk_{p['public_key'][:8]}.key"
            psk_file.write_text(p["preshared_key"])
            args.extend(["preshared-key", str(psk_file)])
        await _run(args)


async def is_wg_running() -> bool:
    if settings.dry_run:
        return False
    code, _, _ = await _run(["wg", "show", settings.wg_interface])
    return code == 0


async def save_client_config(username: str, config: str) -> Path:
    _ensure_dirs()
    path = settings.wg_clients_dir / f"{username}.conf"
    path.write_text(config)
    path.chmod(0o600)
    return path
