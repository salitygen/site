"""Orchestrate WireGuard + shaping + balancer config sync."""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.proxy import Proxy
from app.models.user import VpnUser
from app.services import balancer_export, shaper, wireguard

log = logging.getLogger(__name__)


async def sync_all(db: AsyncSession) -> dict:
    users = (await db.execute(select(VpnUser))).scalars().all()
    proxies = (await db.execute(select(Proxy))).scalars().all()

    peer_dicts = [
        {
            "username": u.username,
            "public_key": u.public_key,
            "vpn_ip": u.vpn_ip,
            "preshared_key": u.preshared_key,
            "enabled": u.enabled,
        }
        for u in users
    ]
    await wireguard.sync_wireguard(peer_dicts)

    shape_dicts = [
        {
            "id": u.id,
            "vpn_ip": u.vpn_ip,
            "rate_down_kbps": u.rate_down_kbps,
            "rate_up_kbps": u.rate_up_kbps,
            "burst_kbps": u.burst_kbps,
            "enabled": u.enabled,
        }
        for u in users
    ]
    await shaper.apply_shaping(shape_dicts)

    proxy_dicts = [
        {
            "id": p.id,
            "name": p.name,
            "host": p.host,
            "port": p.port,
            "username": p.username,
            "password": p.password,
            "proxy_type": p.proxy_type,
            "enabled": p.enabled,
            "weight": p.weight,
            "max_connections": p.max_connections,
        }
        for p in proxies
    ]
    balancer_export.export_proxies(proxy_dicts)

    return {
        "users": len(users),
        "proxies": len(proxies),
        "enabled_users": sum(1 for u in users if u.enabled),
        "enabled_proxies": sum(1 for p in proxies if p.enabled),
    }
