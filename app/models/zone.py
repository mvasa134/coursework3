from datetime import date, datetime
from sqlalchemy import ForeignKey, Unicode, UnicodeText, DECIMAL, SmallInteger, UniqueConstraint, CheckConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship
from typing import Optional, List
from app.db.session import Base
from app.db.types import UtcDateTime


class Zone(Base):
    __tablename__ = "Zones"
    __table_args__ = (
        UniqueConstraint("zone_name", name="UQ_Zones_zone_name"),
        CheckConstraint("latitude BETWEEN -90 AND 90", name="CK_Zones_lat"),
        CheckConstraint("longitude BETWEEN -180 AND 180", name="CK_Zones_lon"),
        CheckConstraint("min_brightness_pct BETWEEN 0 AND 100", name="CK_Zones_min_brightness"),
        Index("IX_Zones_mode", "mode"),
        Index("IX_Zones_coords", "latitude", "longitude"),
        {"schema": "dbo"},
    )

    zone_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    zone_name: Mapped[str] = mapped_column(Unicode(100), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(UnicodeText, nullable=True)
    latitude: Mapped[float] = mapped_column(DECIMAL(9, 6), nullable=False)
    longitude: Mapped[float] = mapped_column(DECIMAL(9, 6), nullable=False)
    mode: Mapped[str] = mapped_column(Unicode(20), ForeignKey("dbo.ZoneModes.code"), default="normal", nullable=False)
    mode_until: Mapped[Optional[datetime]] = mapped_column(UtcDateTime, nullable=True)
    min_brightness_pct: Mapped[int] = mapped_column(SmallInteger, default=10, nullable=False)
    autonomous_mode: Mapped[bool] = mapped_column(default=False, nullable=False)
    safe_brightness_pct: Mapped[int] = mapped_column(SmallInteger, default=100, nullable=False)

    controllers: Mapped[List["Controller"]] = relationship(
        back_populates="zone", lazy="select", cascade="all, delete-orphan", passive_deletes=True
    )
    zone_scenarios: Mapped[List["ZoneScenario"]] = relationship(
        back_populates="zone", lazy="select", cascade="all, delete-orphan", passive_deletes=True
    )
    energy_savings: Mapped[List["EnergySaving"]] = relationship(
        back_populates="zone", lazy="select"
    )

    def __repr__(self) -> str:
        return f"<Zone(zone_id={self.zone_id}, zone_name='{self.zone_name}')>"