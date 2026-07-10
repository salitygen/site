from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin
from app.core.database import get_db
from app.models.admin import Admin
from app.models.user import VpnUser
from app.schemas import UserConfigOut, UserCreate, UserOut, UserUpdate
from app.services import sync, wireguard

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserOut])
async def list_users(
    db: AsyncSession = Depends(get_db),
    _: Admin = Depends(get_current_admin),
) -> list[VpnUser]:
    result = await db.execute(select(VpnUser).order_by(VpnUser.id))
    return list(result.scalars().all())


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(
    body: UserCreate,
    db: AsyncSession = Depends(get_db),
    _: Admin = Depends(get_current_admin),
) -> VpnUser:
    exists = await db.execute(select(VpnUser).where(VpnUser.username == body.username))
    if exists.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Пользователь с таким именем уже существует")

    used = (await db.execute(select(VpnUser.vpn_ip))).scalars().all()
    vpn_ip = wireguard.next_client_ip(set(used))
    priv, pub = await wireguard.gen_keypair()
    psk = await wireguard.gen_psk()
    _, server_pub = await wireguard.get_or_create_server_keys()

    user = VpnUser(
        username=body.username,
        display_name=body.display_name,
        email=body.email,
        notes=body.notes,
        enabled=body.enabled,
        vpn_ip=vpn_ip,
        public_key=pub,
        private_key=priv,
        preshared_key=psk,
        rate_down_kbps=body.rate_down_kbps,
        rate_up_kbps=body.rate_up_kbps,
        burst_kbps=body.burst_kbps,
        traffic_quota_bytes=body.traffic_quota_bytes,
        balance=body.balance,
        expires_at=body.expires_at,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    config = wireguard.render_client_config(priv, vpn_ip, server_pub, psk)
    await wireguard.save_client_config(user.username, config)
    await sync.sync_all(db)
    return user


@router.get("/{user_id}", response_model=UserOut)
async def get_user(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    _: Admin = Depends(get_current_admin),
) -> VpnUser:
    user = await db.get(VpnUser, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    return user


@router.patch("/{user_id}", response_model=UserOut)
async def update_user(
    user_id: int,
    body: UserUpdate,
    db: AsyncSession = Depends(get_db),
    _: Admin = Depends(get_current_admin),
) -> VpnUser:
    user = await db.get(VpnUser, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")

    data = body.model_dump(exclude_unset=True)
    reset = data.pop("reset_traffic", False)
    for k, v in data.items():
        setattr(user, k, v)
    if reset:
        user.traffic_used_bytes = 0

    await db.commit()
    await db.refresh(user)
    await sync.sync_all(db)
    return user


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def delete_user(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    _: Admin = Depends(get_current_admin),
) -> Response:
    user = await db.get(VpnUser, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    await db.delete(user)
    await db.commit()
    await sync.sync_all(db)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{user_id}/config", response_model=UserConfigOut)
async def get_user_config(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    _: Admin = Depends(get_current_admin),
) -> UserConfigOut:
    user = await db.get(VpnUser, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    _, server_pub = await wireguard.get_or_create_server_keys()
    config = wireguard.render_client_config(
        user.private_key, user.vpn_ip, server_pub, user.preshared_key
    )
    await wireguard.save_client_config(user.username, config)
    return UserConfigOut(username=user.username, vpn_ip=user.vpn_ip, config=config)
