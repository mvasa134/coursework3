from datetime import date, datetime
from typing import Optional, List

from sqlalchemy import (
    Unicode,
    Date,
    Boolean,
    ForeignKey,
    UniqueConstraint,
    CheckConstraint,
    Index,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.db.types import UtcDateTime


class Controller(Base):
    __tablename__ = "Controllers"
    __table_args__ = (
        UniqueConstraint("serial_number", name="UQ_Controllers_serial_number"),
        CheckConstraint("status IN (N'online', N'offline')", name="CK_Controllers_status"),
        Index("IX_Controllers_zone", "zone_id"),
        Index("IX_Controllers_status", "status"),
        {"schema": "dbo"},
    )

    controller_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    zone_id: Mapped[int] = mapped_column(
        ForeignKey("dbo.Zones.zone_id", ondelete="NO ACTION"), nullable=False
    )
    serial_number: Mapped[str] = mapped_column(Unicode(50), nullable=False)
    ip_address: Mapped[Optional[str]] = mapped_column(Unicode(45), nullable=True)
    firmware_version: Mapped[Optional[str]] = mapped_column(Unicode(30), nullable=True)
    is_simulator: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(Unicode(20), default="offline", nullable=False)
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(UtcDateTime, nullable=True)
    installed_at: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    zone: Mapped["Zone"] = relationship(back_populates="controllers", lazy="selectin")
    luminaires: Mapped[List["Luminaire"]] = relationship(
        back_populates="controller", lazy="select", passive_deletes="all"
    )
    sensors: Mapped[List["Sensor"]] = relationship(
        back_populates="controller", lazy="select", cascade="all, delete-orphan", passive_deletes=True
    )

    def __repr__(self) -> str:
        return f"<Controller(controller_id={self.controller_id}, serial='{self.serial_number}', status='{self.status}')>"