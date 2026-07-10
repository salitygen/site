"""Collect WireGuard transfer counters into user traffic_used_bytes."""

from __future__ import annotations

import asyncio
import logging
import shutil

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.user import VpnUser

log = logging.getLogger(__name__)


async def collect_wg_transfer(db: AsyncSession) -> int:
    """Update traffic_used_bytes from `wg show <iface> transfer`. Returns updated users count."""
    if settings.dry_run or not shutil.which("wg"):
        return 0

    proc = await asyncio.create_subprocess_exec(
        "wg",
        "show",
        settings.wg_interface,
        "transfer",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await proc.communicate()
    if proc.returncode:
        log.warning("wg transfer failed: %s", err.decode())
        return 0

    # lines: <public_key>\t<rx_bytes>\t<tx_bytes>
    transfers: dict[str, int] = {}
    for line in out.decode().splitlines():
        parts = line.split()
        if len(parts) >= 3:
            pk, rx, tx = parts[0], int(parts[1]), int(parts[2])
            transfers[pk] = rx + tx

    if not transfers:
        return 0

    users = (await db.execute(select(VpnUser))).scalars().all()
    updated = 0
    for u in users:
        total = transfers.get(u.public_key)
        if total is None:
            continue
        if total != u.traffic_used_bytes:
            u.traffic_used_bytes = total
            # Auto-disable if quota exceeded
            if u.traffic_quota_bytes > 0 and total >= u.traffic_quota_bytes and u.enabled:
                u.enabled = False
                log.info("User %s disabled: quota exceeded", u.username)
            updated += 1
    if updated:
        await db.commit()
    return updated
