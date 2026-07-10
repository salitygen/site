"""Sync balancer runtime stats into Proxy rows."""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.proxy import Proxy
from app.services.balancer_export import read_balancer_state

log = logging.getLogger(__name__)


async def sync_balancer_stats(db: AsyncSession) -> int:
    state = read_balancer_state()
    by_id = {int(p["id"]): p for p in state.get("proxies", []) if "id" in p}
    if not by_id:
        return 0
    proxies = (await db.execute(select(Proxy))).scalars().all()
    updated = 0
    for p in proxies:
        s = by_id.get(p.id)
        if not s:
            continue
        p.active_connections = int(s.get("active", 0))
        p.total_bytes_up = int(s.get("bytes_up", 0))
        p.total_bytes_down = int(s.get("bytes_down", 0))
        p.healthy = bool(s.get("healthy", True))
        p.last_error = s.get("last_error")
        updated += 1
    if updated:
        await db.commit()
    return updated
