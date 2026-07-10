from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class LoginIn(BaseModel):
    username: str
    password: str


class ProxyBase(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(ge=1, le=65535)
    username: str | None = None
    password: str | None = None
    proxy_type: Literal["http", "socks5"] = "socks5"
    enabled: bool = True
    weight: int = Field(default=100, ge=1, le=10000)
    max_connections: int = Field(default=0, ge=0)
    notes: str | None = None


class ProxyCreate(ProxyBase):
    pass


class ProxyUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    host: str | None = None
    port: int | None = Field(default=None, ge=1, le=65535)
    username: str | None = None
    password: str | None = None
    proxy_type: Literal["http", "socks5"] | None = None
    enabled: bool | None = None
    weight: int | None = Field(default=None, ge=1, le=10000)
    max_connections: int | None = Field(default=None, ge=0)
    notes: str | None = None


class ProxyOut(ProxyBase):
    id: int
    active_connections: int
    total_bytes_up: int
    total_bytes_down: int
    last_error: str | None
    healthy: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class UserCreate(BaseModel):
    username: str = Field(min_length=2, max_length=64, pattern=r"^[a-zA-Z0-9_\-\.]+$")
    display_name: str | None = None
    email: str | None = None
    notes: str | None = None
    enabled: bool = True
    rate_down_kbps: int = Field(default=0, ge=0)
    rate_up_kbps: int = Field(default=0, ge=0)
    burst_kbps: int = Field(default=0, ge=0)
    traffic_quota_bytes: int = Field(default=0, ge=0)
    balance: int = Field(default=0)
    expires_at: datetime | None = None


class UserUpdate(BaseModel):
    display_name: str | None = None
    email: str | None = None
    notes: str | None = None
    enabled: bool | None = None
    rate_down_kbps: int | None = Field(default=None, ge=0)
    rate_up_kbps: int | None = Field(default=None, ge=0)
    burst_kbps: int | None = Field(default=None, ge=0)
    traffic_quota_bytes: int | None = Field(default=None, ge=0)
    balance: int | None = None
    expires_at: datetime | None = None
    reset_traffic: bool = False


class UserOut(BaseModel):
    id: int
    username: str
    display_name: str | None
    email: str | None
    notes: str | None
    enabled: bool
    vpn_ip: str
    public_key: str
    rate_down_kbps: int
    rate_up_kbps: int
    burst_kbps: int
    traffic_quota_bytes: int
    traffic_used_bytes: int
    balance: int
    expires_at: datetime | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class UserConfigOut(BaseModel):
    username: str
    vpn_ip: str
    config: str
    qr_hint: str = "Импортируйте .conf в приложение WireGuard"


class DashboardOut(BaseModel):
    users_total: int
    users_enabled: int
    proxies_total: int
    proxies_enabled: int
    proxies_healthy: int
    active_connections: int
    traffic_total_bytes: int


class SystemStatusOut(BaseModel):
    dry_run: bool
    wg_interface: str
    wg_running: bool
    balancer_running: bool
    shaper_applied: bool
    message: str
