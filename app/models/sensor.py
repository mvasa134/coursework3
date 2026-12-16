
from datetime import date
from typing import Optional
from typing import Optional, List
from sqlalchemy import (
    Unicode,
    Date,
    Boolean,
    ForeignKey,
    CheckConstraint,
    Index,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
class Sensor(Base):
    __tablename__ = "Sensors"
    __table_args__ = (
        CheckConstraint("sensor_type IN (N'motion', N'light')", name="CK_Sensors_type"),
        Index("IX_Sensors_controller", "controller_id"),
        Index("IX_Sensors_luminaire", "luminaire_id"),
        {"schema": "dbo"},
    )

    sensor_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    controller_id: Mapped[int] = mapped_column(
        ForeignKey("dbo.Controllers.controller_id", ondelete="CASCADE"), nullable=False
    )
    luminaire_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("dbo.Luminaires.luminaire_id", ondelete="NO ACTION"), nullable=True
    )
    sensor_type: Mapped[str] = mapped_column(Unicode(20), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    installed_at: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    controller: Mapped["Controller"] = relationship(back_populates="sensors", lazy="selectin")
    luminaire: Mapped[Optional["Luminaire"]] = relationship(back_populates="sensors", lazy="selectin")
    events: Mapped[List["SensorEvent"]] = relationship(
        back_populates="sensor", lazy="select", cascade="all, delete-orphan", passive_deletes=True
    )

    def __repr__(self) -> str:
        return f"<Sensor(sensor_id={self.sensor_id}, type='{self.sensor_type}', controller_id={self.controller_id})>"