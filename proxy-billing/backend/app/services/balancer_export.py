"""Export proxy list for the load balancer process."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from app.core.config import settings

log = logging.getLogger(__name__)


def export_proxies(proxies: list[dict]) -> Path:
    """
    proxies: [{id, name, host, port, username, password, proxy_type, enabled, weight, max_connections}]
    """
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    path = settings.balancer_config_path
    payload = {
        "listen_host": settings.balancer_listen_host,
        "listen_port": settings.balancer_listen_port,
        "http_port": settings.balancer_http_port,
        "proxies": [
            {
                "id": p["id"],
                "name": p["name"],
                "host": p["host"],
                "port": p["port"],
                "username": p.get("username"),
                "password": p.get("password"),
                "type": p["proxy_type"],
                "enabled": p.get("enabled", True),
                "weight": p.get("weight", 100),
                "max_connections": p.get("max_connections", 0),
            }
            for p in proxies
        ],
    }
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    tmp.replace(path)
    log.info("Exported %d proxies to %s", len(payload["proxies"]), path)
    return path


def read_balancer_state() -> dict:
    path = settings.balancer_state_path
    if not path.exists():
        return {"running": False, "active_connections": 0, "proxies": []}
    try:
        return json.loads(path.read_text())
    except Exception:
        return {"running": False, "active_connections": 0, "proxies": []}
