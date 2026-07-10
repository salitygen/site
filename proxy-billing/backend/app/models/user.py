from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text, BigInteger, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class VpnUser(Base):
    __tablename__ = "vpn_users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    display_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)

    # WireGuard
    vpn_ip: Mapped[str] = mapped_column(String(45), unique=True)
    public_key: Mapped[str] = mapped_column(String(64), unique=True)
    private_key: Mapped[str] = mapped_column(String(64))
    preshared_key: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # Traffic shaping (kbps). 0 = unlimited
    rate_down_kbps: Mapped[int] = mapped_column(Integer, default=0)
    rate_up_kbps: Mapped[int] = mapped_column(Integer, default=0)
    burst_kbps: Mapped[int] = mapped_column(Integer, default=0)

    # Quota (bytes). 0 = unlimited
    traffic_quota_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    traffic_used_bytes: Mapped[int] = mapped_column(BigInteger, default=0)

    # Billing
    balance: Mapped[int] = mapped_column(Integer, default=0)  # kopecks / cents
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
