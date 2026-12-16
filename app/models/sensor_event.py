from datetime import datetime
from sqlalchemy import (
    CheckConstraint,
    DECIMAL,
    ForeignKey,
    Index,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.session import Base
from app.db.types import UtcDateTime


class SensorEvent(Base):

    __tablename__ = "SensorEvents"
    __table_args__ = (
        Index("IX_SensorEvents_sensor_time", "sensor_id", "recorded_at"),
        CheckConstraint("reading_value >= 0", name="CK_SensorEvents_reading"),
        {"schema": "dbo"},
    )

    event_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    sensor_id: Mapped[int] = mapped_column(
        ForeignKey("dbo.Sensors.sensor_id", ondelete="CASCADE"), nullable=False
    )
    recorded_at: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)
    reading_value: Mapped[float] = mapped_column(DECIMAL(10, 2), nullable=False)

    sensor: Mapped["Sensor"] = relationship(back_populates="events", lazy="selectin")

    def __repr__(self) -> str:
        return f"<SensorEvent(id={self.event_id}, sensor_id={self.sensor_id}, value={self.reading_value})>"