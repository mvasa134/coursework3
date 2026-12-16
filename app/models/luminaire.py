"""Модель світильників."""

from datetime import date
from typing import Optional, List

from sqlalchemy import (
    Unicode,
    Date,
    DECIMAL,
    SmallInteger,
    Boolean,
    ForeignKey,
    UniqueConstraint,
    CheckConstraint,
    Index,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


class Luminaire(Base):
    __tablename__ = "Luminaires"
    __table_args__ = (
        UniqueConstraint("controller_id", "position_no", name="UQ_Luminaires_pos"),
        CheckConstraint("current_brightness_pct BETWEEN 0 AND 100", name="CK_Luminaires_brightness"),
        CheckConstraint("latitude BETWEEN -90 AND 90", name="CK_Luminaires_latitude"),
        CheckConstraint("longitude BETWEEN -180 AND 180", name="CK_Luminaires_longitude"),
        CheckConstraint("position_no >= 1", name="CK_Luminaires_position"),
        CheckConstraint("rated_power_w > 0", name="CK_Luminaires_power"),
        Index("IX_Luminaires_controller", "controller_id"),
        Index("IX_Luminaires_state", "state"),
        Index("IX_Luminaires_coords", "latitude", "longitude"),
        {"schema": "dbo"},
    )

    luminaire_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    controller_id: Mapped[int] = mapped_column(
        ForeignKey("dbo.Controllers.controller_id", ondelete="NO ACTION"), nullable=False
    )
    position_no: Mapped[int] = mapped_column(nullable=False)
    latitude: Mapped[float] = mapped_column(DECIMAL(9, 6), nullable=False)
    longitude: Mapped[float] = mapped_column(DECIMAL(9, 6), nullable=False)
    rated_power_w: Mapped[float] = mapped_column(DECIMAL(6, 1), nullable=False)
    current_brightness_pct: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    phase: Mapped[int] = mapped_column(SmallInteger, default=1, server_default="1", nullable=False)
    state: Mapped[str] = mapped_column(Unicode(20), ForeignKey("dbo.LuminaireStates.code"), default="normal", nullable=False)
    installed_at: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    controller: Mapped["Controller"] = relationship(back_populates="luminaires", lazy="selectin")
    sensors: Mapped[List["Sensor"]] = relationship(
        back_populates="luminaire", lazy="select", cascade="all, delete-orphan", passive_deletes=True
    )
    telemetry: Mapped[List["Telemetry"]] = relationship(
        back_populates="luminaire", lazy="select", cascade="all, delete-orphan", passive_deletes=True
    )
    commands: Mapped[List["BrightnessCommand"]] = relationship(
        back_populates="luminaire", lazy="select", cascade="all, delete-orphan", passive_deletes=True
    )
    incidents: Mapped[List["Incident"]] = relationship(
        back_populates="luminaire", lazy="select", passive_deletes="all"
    )

    def __repr__(self) -> str:
        return f"<Luminaire(luminaire_id={self.luminaire_id}, controller_id={self.controller_id}, pos={self.position_no}, state='{self.state}')>"