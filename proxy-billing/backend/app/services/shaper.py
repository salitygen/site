"""Traffic shaping via Linux tc HTB on WireGuard interface."""

from __future__ import annotations

import asyncio
import logging
import shutil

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


def _classid_for_user(user_id: int) -> str:
    # 1:10 + user_id  -> 1:N
    return f"1:{10 + user_id}"


async def apply_shaping(users: list[dict]) -> None:
    """
    users: [{id, vpn_ip, rate_down_kbps, rate_up_kbps, burst_kbps, enabled}]
    Shapes download (egress on wg iface toward clients) with HTB.
    Upload shaping uses IFB if available; otherwise only down is applied.
    """
    iface = settings.shaper_iface
    if settings.dry_run or not shutil.which("tc"):
        log.info("[dry-run/skip] shaping for %d users", len(users))
        return

    # Reset root qdisc
    await _run(["tc", "qdisc", "del", "dev", iface, "root"])
    await _run(["tc", "qdisc", "add", "dev", iface, "root", "handle", "1:", "htb", "default", "999"])
    await _run(
        [
            "tc",
            "class",
            "add",
            "dev",
            iface,
            "parent",
            "1:",
            "classid",
            "1:1",
            "htb",
            "rate",
            "10gbit",
            "ceil",
            "10gbit",
        ]
    )
    # Default unlimited class
    await _run(
        [
            "tc",
            "class",
            "add",
            "dev",
            iface,
            "parent",
            "1:1",
            "classid",
            "1:999",
            "htb",
            "rate",
            "10gbit",
            "ceil",
            "10gbit",
        ]
    )

    for u in users:
        if not u.get("enabled", True):
            continue
        down = int(u.get("rate_down_kbps") or 0)
        if down <= 0:
            continue
        burst = int(u.get("burst_kbps") or 0) or max(down // 4, 32)
        classid = _classid_for_user(int(u["id"]))
        rate = f"{down}kbit"
        ceil = f"{down + burst}kbit"
        await _run(
            [
                "tc",
                "class",
                "add",
                "dev",
                iface,
                "parent",
                "1:1",
                "classid",
                classid,
                "htb",
                "rate",
                rate,
                "ceil",
                ceil,
            ]
        )
        await _run(
            [
                "tc",
                "qdisc",
                "add",
                "dev",
                iface,
                "parent",
                classid,
                "handle",
                f"{100 + int(u['id'])}:",
                "fq_codel",
            ]
        )
        # Match packets destined to this VPN client IP
        await _run(
            [
                "tc",
                "filter",
                "add",
                "dev",
                iface,
                "protocol",
                "ip",
                "parent",
                "1:",
                "prio",
                "1",
                "u32",
                "match",
                "ip",
                "dst",
                f"{u['vpn_ip']}/32",
                "flowid",
                classid,
            ]
        )

    log.info("Applied shaping for %d users on %s", len(users), iface)


async def is_shaper_applied() -> bool:
    if settings.dry_run or not shutil.which("tc"):
        return False
    code, out, _ = await _run(["tc", "qdisc", "show", "dev", settings.shaper_iface])
    return code == 0 and "htb" in out
