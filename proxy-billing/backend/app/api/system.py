from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin
from app.core.config import settings
from app.core.database import get_db
from app.models.admin import Admin
from app.models.proxy import Proxy
from app.models.user import VpnUser
from app.schemas import DashboardOut, SystemStatusOut
from app.services import balancer_export, shaper, sync, wireguard

router = APIRouter(tags=["system"])


@router.get("/dashboard", response_model=DashboardOut)
async def dashboard(
    db: AsyncSession = Depends(get_db),
    _: Admin = Depends(get_current_admin),
) -> DashboardOut:
    users_total = await db.scalar(select(func.count()).select_from(VpnUser)) or 0
    users_enabled = await db.scalar(select(func.count()).select_from(VpnUser).where(VpnUser.enabled.is_(True))) or 0
    proxies_total = await db.scalar(select(func.count()).select_from(Proxy)) or 0
    proxies_enabled = await db.scalar(select(func.count()).select_from(Proxy).where(Proxy.enabled.is_(True))) or 0
    proxies_healthy = (
        await db.scalar(
            select(func.count()).select_from(Proxy).where(Proxy.enabled.is_(True), Proxy.healthy.is_(True))
        )
        or 0
    )
    traffic_total = await db.scalar(select(func.coalesce(func.sum(VpnUser.traffic_used_bytes), 0))) or 0
    state = balancer_export.read_balancer_state()
    return DashboardOut(
        users_total=users_total,
        users_enabled=users_enabled,
        proxies_total=proxies_total,
        proxies_enabled=proxies_enabled,
        proxies_healthy=proxies_healthy,
        active_connections=int(state.get("active_connections", 0)),
        traffic_total_bytes=int(traffic_total),
    )


@router.post("/system/sync")
async def force_sync(
    db: AsyncSession = Depends(get_db),
    _: Admin = Depends(get_current_admin),
) -> dict:
    result = await sync.sync_all(db)
    return {"ok": True, **result}


@router.get("/system/status", response_model=SystemStatusOut)
async def system_status(
    _: Admin = Depends(get_current_admin),
) -> SystemStatusOut:
    wg = await wireguard.is_wg_running()
    shaped = await shaper.is_shaper_applied()
    state = balancer_export.read_balancer_state()
    bal = bool(state.get("running"))
    msg = "Режим разработки (dry-run)" if settings.dry_run else "Система готова"
    return SystemStatusOut(
        dry_run=settings.dry_run,
        wg_interface=settings.wg_interface,
        wg_running=wg,
        balancer_running=bal,
        shaper_applied=shaped,
        message=msg,
    )
