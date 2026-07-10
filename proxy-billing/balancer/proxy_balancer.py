"""
SOCKS5 + HTTP CONNECT load balancer over upstream HTTP/SOCKS5 proxies.

Selects upstream by least active connections weighted by `weight`.
Config is reloaded from JSON written by the billing API.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import logging
import os
import socket
import struct
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

log = logging.getLogger("proxy-balancer")


@dataclass
class Upstream:
    id: int
    name: str
    host: str
    port: int
    username: str | None
    password: str | None
    type: str  # http | socks5
    enabled: bool = True
    weight: int = 100
    max_connections: int = 0
    active: int = 0
    bytes_up: int = 0
    bytes_down: int = 0
    errors: int = 0
    last_error: str | None = None
    healthy: bool = True


@dataclass
class BalancerState:
    proxies: list[Upstream] = field(default_factory=list)
    config_mtime: float = 0.0
    active_total: int = 0
    started_at: float = field(default_factory=time.time)


STATE = BalancerState()
STATE_LOCK = asyncio.Lock()


def load_config(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text())


def apply_config(data: dict[str, Any]) -> None:
    existing = {p.id: p for p in STATE.proxies}
    new_list: list[Upstream] = []
    for item in data.get("proxies", []):
        pid = int(item["id"])
        old = existing.get(pid)
        up = Upstream(
            id=pid,
            name=item["name"],
            host=item["host"],
            port=int(item["port"]),
            username=item.get("username"),
            password=item.get("password"),
            type=item.get("type", "socks5"),
            enabled=bool(item.get("enabled", True)),
            weight=int(item.get("weight", 100)),
            max_connections=int(item.get("max_connections", 0)),
            active=old.active if old else 0,
            bytes_up=old.bytes_up if old else 0,
            bytes_down=old.bytes_down if old else 0,
            errors=old.errors if old else 0,
            last_error=old.last_error if old else None,
            healthy=old.healthy if old else True,
        )
        new_list.append(up)
    STATE.proxies = new_list


def pick_upstream() -> Upstream | None:
    candidates = [
        p
        for p in STATE.proxies
        if p.enabled
        and p.healthy
        and (p.max_connections <= 0 or p.active < p.max_connections)
    ]
    if not candidates:
        # fallback: allow unhealthy if nothing else
        candidates = [p for p in STATE.proxies if p.enabled]
    if not candidates:
        return None
    # least connections / weight — higher weight preferred when idle
    def score(p: Upstream) -> float:
        w = max(p.weight, 1)
        return (p.active + 1) / w

    return min(candidates, key=score)


async def write_state(path: Path) -> None:
    payload = {
        "running": True,
        "started_at": STATE.started_at,
        "active_connections": STATE.active_total,
        "proxies": [
            {
                "id": p.id,
                "name": p.name,
                "active": p.active,
                "bytes_up": p.bytes_up,
                "bytes_down": p.bytes_down,
                "errors": p.errors,
                "last_error": p.last_error,
                "healthy": p.healthy,
                "enabled": p.enabled,
            }
            for p in STATE.proxies
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    tmp.replace(path)


async def config_watcher(config_path: Path, state_path: Path) -> None:
    while True:
        try:
            if config_path.exists():
                mtime = config_path.stat().st_mtime
                if mtime != STATE.config_mtime:
                    data = load_config(config_path)
                    apply_config(data)
                    STATE.config_mtime = mtime
                    log.info("Reloaded config: %d proxies", len(STATE.proxies))
            await write_state(state_path)
        except Exception as exc:
            log.exception("config watcher error: %s", exc)
        await asyncio.sleep(2)


async def pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, upstream: Upstream, direction: str) -> int:
    total = 0
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            writer.write(data)
            await writer.drain()
            total += len(data)
            if direction == "up":
                upstream.bytes_up += len(data)
            else:
                upstream.bytes_down += len(data)
    except (asyncio.CancelledError, ConnectionError, OSError):
        pass
    finally:
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass
    return total


async def connect_socks5_upstream(
    up: Upstream, dest_host: str, dest_port: int
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    reader, writer = await asyncio.open_connection(up.host, up.port)
    # greeting
    if up.username:
        writer.write(b"\x05\x02\x00\x02")  # no-auth + user/pass
    else:
        writer.write(b"\x05\x01\x00")
    await writer.drain()
    resp = await reader.readexactly(2)
    if resp[0] != 5:
        raise ConnectionError("bad SOCKS5 version from upstream")
    if resp[1] == 2:
        if not up.username:
            raise ConnectionError("upstream requires auth")
        u = up.username.encode()
        p = (up.password or "").encode()
        writer.write(b"\x01" + bytes([len(u)]) + u + bytes([len(p)]) + p)
        await writer.drain()
        auth = await reader.readexactly(2)
        if auth[1] != 0:
            raise ConnectionError("SOCKS5 auth failed")
    elif resp[1] != 0:
        raise ConnectionError(f"SOCKS5 method rejected: {resp[1]}")

    # connect request
    host_b = dest_host.encode()
    req = b"\x05\x01\x00\x03" + bytes([len(host_b)]) + host_b + struct.pack("!H", dest_port)
    writer.write(req)
    await writer.drain()
    hdr = await reader.readexactly(4)
    if hdr[1] != 0:
        raise ConnectionError(f"SOCKS5 connect failed: {hdr[1]}")
    atyp = hdr[3]
    if atyp == 1:
        await reader.readexactly(4 + 2)
    elif atyp == 3:
        ln = (await reader.readexactly(1))[0]
        await reader.readexactly(ln + 2)
    elif atyp == 4:
        await reader.readexactly(16 + 2)
    else:
        raise ConnectionError("unknown SOCKS5 atyp")
    return reader, writer


async def connect_http_upstream(
    up: Upstream, dest_host: str, dest_port: int
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    reader, writer = await asyncio.open_connection(up.host, up.port)
    auth = ""
    if up.username:
        token = base64.b64encode(f"{up.username}:{up.password or ''}".encode()).decode()
        auth = f"Proxy-Authorization: Basic {token}\r\n"
    req = (
        f"CONNECT {dest_host}:{dest_port} HTTP/1.1\r\n"
        f"Host: {dest_host}:{dest_port}\r\n"
        f"{auth}"
        f"Proxy-Connection: Keep-Alive\r\n"
        f"\r\n"
    )
    writer.write(req.encode())
    await writer.drain()
    # read response headers
    buf = b""
    while b"\r\n\r\n" not in buf:
        chunk = await reader.read(4096)
        if not chunk:
            raise ConnectionError("HTTP upstream closed")
        buf += chunk
        if len(buf) > 65536:
            raise ConnectionError("HTTP upstream header too large")
    status_line = buf.split(b"\r\n", 1)[0].decode(errors="replace")
    if " 200 " not in status_line and not status_line.endswith(" 200"):
        raise ConnectionError(f"HTTP CONNECT failed: {status_line}")
    return reader, writer


async def open_upstream(up: Upstream, host: str, port: int) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    if up.type == "http":
        return await connect_http_upstream(up, host, port)
    return await connect_socks5_upstream(up, host, port)


async def handle_socks5_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    peer = writer.get_extra_info("peername")
    up: Upstream | None = None
    try:
        header = await reader.readexactly(2)
        nmethods = header[1]
        methods = await reader.readexactly(nmethods)
        # no auth for local VPN clients
        writer.write(b"\x05\x00")
        await writer.drain()

        req = await reader.readexactly(4)
        if req[0] != 5 or req[1] != 1:
            writer.write(b"\x05\x07\x00\x01\x00\x00\x00\x00\x00\x00")
            await writer.drain()
            return
        atyp = req[3]
        if atyp == 1:
            addr = await reader.readexactly(4)
            host = socket.inet_ntoa(addr)
        elif atyp == 3:
            ln = (await reader.readexactly(1))[0]
            host = (await reader.readexactly(ln)).decode()
        elif atyp == 4:
            addr = await reader.readexactly(16)
            host = socket.inet_ntop(socket.AF_INET6, addr)
        else:
            writer.write(b"\x05\x08\x00\x01\x00\x00\x00\x00\x00\x00")
            await writer.drain()
            return
        port = struct.unpack("!H", await reader.readexactly(2))[0]

        up = pick_upstream()
        if not up:
            writer.write(b"\x05\x01\x00\x01\x00\x00\x00\x00\x00\x00")
            await writer.drain()
            return

        up.active += 1
        STATE.active_total += 1
        try:
            up_reader, up_writer = await open_upstream(up, host, port)
            up.healthy = True
            up.last_error = None
        except Exception as exc:
            up.errors += 1
            up.last_error = str(exc)
            up.healthy = False
            log.warning("upstream %s failed for %s:%s: %s", up.name, host, port, exc)
            writer.write(b"\x05\x01\x00\x01\x00\x00\x00\x00\x00\x00")
            await writer.drain()
            return

        # success reply
        writer.write(b"\x05\x00\x00\x01\x00\x00\x00\x00\x00\x00")
        await writer.drain()
        log.info("SOCKS %s -> %s:%s via %s (from %s)", peer, host, port, up.name, peer)

        t1 = asyncio.create_task(pipe(reader, up_writer, up, "up"))
        t2 = asyncio.create_task(pipe(up_reader, writer, up, "down"))
        await asyncio.wait({t1, t2}, return_when=asyncio.FIRST_COMPLETED)
        for t in (t1, t2):
            t.cancel()
    except (asyncio.IncompleteReadError, ConnectionError, OSError) as exc:
        log.debug("client closed: %s", exc)
    finally:
        if up is not None:
            up.active = max(0, up.active - 1)
            STATE.active_total = max(0, STATE.active_total - 1)
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass


async def handle_http_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    peer = writer.get_extra_info("peername")
    up: Upstream | None = None
    try:
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = await reader.read(4096)
            if not chunk:
                return
            buf += chunk
            if len(buf) > 65536:
                return
        header_raw, rest = buf.split(b"\r\n\r\n", 1)
        lines = header_raw.decode(errors="replace").split("\r\n")
        if not lines:
            return
        parts = lines[0].split()
        if len(parts) < 3:
            return
        method, target, _ = parts[0], parts[1], parts[2]

        if method.upper() == "CONNECT":
            host, port_s = target.rsplit(":", 1)
            port = int(port_s)
        else:
            # absolute-form proxy request
            if not target.startswith("http://"):
                writer.write(b"HTTP/1.1 400 Bad Request\r\n\r\n")
                await writer.drain()
                return
            without = target[7:]
            hostport, _, path = without.partition("/")
            if ":" in hostport:
                host, port_s = hostport.rsplit(":", 1)
                port = int(port_s)
            else:
                host, port = hostport, 80
            # For non-CONNECT we still tunnel via CONNECT to upstream then rewrite — simplified: only CONNECT
            writer.write(b"HTTP/1.1 501 Not Implemented\r\n\r\nOnly CONNECT supported\r\n")
            await writer.drain()
            return

        up = pick_upstream()
        if not up:
            writer.write(b"HTTP/1.1 502 Bad Gateway\r\n\r\nNo upstream proxies\r\n")
            await writer.drain()
            return

        up.active += 1
        STATE.active_total += 1
        try:
            up_reader, up_writer = await open_upstream(up, host, port)
            up.healthy = True
            up.last_error = None
        except Exception as exc:
            up.errors += 1
            up.last_error = str(exc)
            up.healthy = False
            writer.write(b"HTTP/1.1 502 Bad Gateway\r\n\r\nUpstream failed\r\n")
            await writer.drain()
            return

        writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        await writer.drain()
        if rest:
            up_writer.write(rest)
            await up_writer.drain()
            up.bytes_up += len(rest)

        log.info("HTTP %s -> %s:%s via %s", peer, host, port, up.name)
        t1 = asyncio.create_task(pipe(reader, up_writer, up, "up"))
        t2 = asyncio.create_task(pipe(up_reader, writer, up, "down"))
        await asyncio.wait({t1, t2}, return_when=asyncio.FIRST_COMPLETED)
        for t in (t1, t2):
            t.cancel()
    except Exception as exc:
        log.debug("http client error: %s", exc)
    finally:
        if up is not None:
            up.active = max(0, up.active - 1)
            STATE.active_total = max(0, STATE.active_total - 1)
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass


async def run(config_path: Path, state_path: Path, socks_host: str, socks_port: int, http_port: int) -> None:
    if config_path.exists():
        apply_config(load_config(config_path))
        STATE.config_mtime = config_path.stat().st_mtime

    watcher = asyncio.create_task(config_watcher(config_path, state_path))
    socks_server = await asyncio.start_server(handle_socks5_client, socks_host, socks_port)
    http_server = await asyncio.start_server(handle_http_client, socks_host, http_port)
    log.info("SOCKS5 on %s:%s, HTTP CONNECT on %s:%s", socks_host, socks_port, socks_host, http_port)
    async with socks_server, http_server:
        await asyncio.gather(socks_server.serve_forever(), http_server.serve_forever(), watcher)


def main() -> None:
    parser = argparse.ArgumentParser(description="Proxy load balancer")
    parser.add_argument("--config", default=os.environ.get("BALANCER_CONFIG", "/var/lib/proxy-billing/proxies.json"))
    parser.add_argument("--state", default=os.environ.get("BALANCER_STATE", "/var/lib/proxy-billing/balancer_state.json"))
    parser.add_argument("--host", default=os.environ.get("BALANCER_HOST", "0.0.0.0"))
    parser.add_argument("--socks-port", type=int, default=int(os.environ.get("BALANCER_SOCKS_PORT", "1080")))
    parser.add_argument("--http-port", type=int, default=int(os.environ.get("BALANCER_HTTP_PORT", "8080")))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        asyncio.run(run(Path(args.config), Path(args.state), args.host, args.socks_port, args.http_port))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
