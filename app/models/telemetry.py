from datetime import datetime
from typing import Optional

from sqlalchemy import (
    DECIMAL,
    SmallInteger,
    ForeignKey,
    CheckConstraint,
    Index,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.db.types import UtcDateTime


class Telemetry(Base):
    __tablename__ = "Telemetry"
    __table_args__ = (
        CheckConstraint("brightness_pct BETWEEN 0 AND 100", name="CK_Telemetry_brightness"),
        CheckConstraint("voltage_v IS NULL OR voltage_v BETWEEN 0 AND 500", name="CK_Telemetry_voltage"),
        CheckConstraint("current_a IS NULL OR current_a >= 0", name="CK_Telemetry_current"),
        CheckConstraint("power_w IS NULL OR power_w >= 0", name="CK_Telemetry_power"),
        CheckConstraint("temperature_c IS NULL OR temperature_c BETWEEN -60 AND 150", name="CK_Telemetry_temperature"),
        CheckConstraint("cos_phi IS NULL OR cos_phi BETWEEN 0 AND 1", name="CK_Telemetry_cos_phi"),
        Index("IX_Telemetry_lum_time", "luminaire_id", "measured_at"),
        Index("IX_Telemetry_time", "measured_at"),
        {"schema": "dbo"},
    )

    telemetry_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    luminaire_id: Mapped[int] = mapped_column(
        ForeignKey("dbo.Luminaires.luminaire_id", ondelete="CASCADE"), nullable=False
    )
    measured_at: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False, default=datetime.utcnow)
    voltage_v: Mapped[float] = mapped_column(DECIMAL(6, 2), nullable=False)
    current_a: Mapped[float] = mapped_column(DECIMAL(6, 3), nullable=False)
    power_w: Mapped[float] = mapped_column(DECIMAL(7, 2), nullable=False)
    brightness_pct: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    temperature_c: Mapped[Optional[float]] = mapped_column(DECIMAL(5, 2), nullable=True)
    cos_phi: Mapped[Optional[float]] = mapped_column(DECIMAL(3, 2), nullable=True)

    luminaire: Mapped["Luminaire"] = relationship(back_populates="telemetry", lazy="selectin")

    def __repr__(self) -> str:
        return f"<Telemetry(id={self.telemetry_id}, luminaire_id={self.luminaire_id}, power={self.power_w}W, brightness={self.brightness_pct}%)>"