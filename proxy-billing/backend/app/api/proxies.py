from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin
from app.core.database import get_db
from app.models.admin import Admin
from app.models.proxy import Proxy
from app.schemas import ProxyCreate, ProxyOut, ProxyUpdate
from app.services import sync

router = APIRouter(prefix="/proxies", tags=["proxies"])


@router.get("", response_model=list[ProxyOut])
async def list_proxies(
    db: AsyncSession = Depends(get_db),
    _: Admin = Depends(get_current_admin),
) -> list[Proxy]:
    result = await db.execute(select(Proxy).order_by(Proxy.id))
    return list(result.scalars().all())


@router.post("", response_model=ProxyOut, status_code=status.HTTP_201_CREATED)
async def create_proxy(
    body: ProxyCreate,
    db: AsyncSession = Depends(get_db),
    _: Admin = Depends(get_current_admin),
) -> Proxy:
    exists = await db.execute(select(Proxy).where(Proxy.name == body.name))
    if exists.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Прокси с таким именем уже существует")
    proxy = Proxy(**body.model_dump())
    db.add(proxy)
    await db.commit()
    await db.refresh(proxy)
    await sync.sync_all(db)
    return proxy


@router.get("/{proxy_id}", response_model=ProxyOut)
async def get_proxy(
    proxy_id: int,
    db: AsyncSession = Depends(get_db),
    _: Admin = Depends(get_current_admin),
) -> Proxy:
    proxy = await db.get(Proxy, proxy_id)
    if not proxy:
        raise HTTPException(status_code=404, detail="Прокси не найден")
    return proxy


@router.patch("/{proxy_id}", response_model=ProxyOut)
async def update_proxy(
    proxy_id: int,
    body: ProxyUpdate,
    db: AsyncSession = Depends(get_db),
    _: Admin = Depends(get_current_admin),
) -> Proxy:
    proxy = await db.get(Proxy, proxy_id)
    if not proxy:
        raise HTTPException(status_code=404, detail="Прокси не найден")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(proxy, k, v)
    await db.commit()
    await db.refresh(proxy)
    await sync.sync_all(db)
    return proxy


@router.delete("/{proxy_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def delete_proxy(
    proxy_id: int,
    db: AsyncSession = Depends(get_db),
    _: Admin = Depends(get_current_admin),
) -> Response:
    proxy = await db.get(Proxy, proxy_id)
    if not proxy:
        raise HTTPException(status_code=404, detail="Прокси не найден")
    await db.delete(proxy)
    await db.commit()
    await sync.sync_all(db)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
