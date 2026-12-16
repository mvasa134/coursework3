from datetime import date

from sqlalchemy import (
    Date,
    DECIMAL,
    ForeignKey,
    UniqueConstraint,
    CheckConstraint,
    Computed,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


class EnergySaving(Base):
    __tablename__ = "EnergySavings"
    __table_args__ = (
        UniqueConstraint("zone_id", "period_date", name="UQ_Savings_zone_date"),
        CheckConstraint("actual_kwh >= 0 AND baseline_kwh >= 0", name="CK_Savings_nonneg"),
        {"schema": "dbo"},
    )

    saving_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    zone_id: Mapped[int] = mapped_column(
        ForeignKey("dbo.Zones.zone_id", ondelete="CASCADE"), nullable=False
    )
    period_date: Mapped[date] = mapped_column(Date, nullable=False)
    actual_kwh: Mapped[float] = mapped_column(DECIMAL(12, 3), nullable=False)
    baseline_kwh: Mapped[float] = mapped_column(DECIMAL(12, 3), nullable=False)
    co2_saved_kg: Mapped[float] = mapped_column(DECIMAL(12, 3), nullable=False)
    savings_kwh: Mapped[float] = mapped_column(
        DECIMAL(12, 3),
        Computed("baseline_kwh - actual_kwh", persisted=True),
        nullable=False,
    )

    zone: Mapped["Zone"] = relationship(back_populates="energy_savings", lazy="selectin")

    def __repr__(self) -> str:
        return f"<EnergySaving(zone_id={self.zone_id}, date={self.period_date}, actual={self.actual_kwh}, baseline={self.baseline_kwh}, savings={self.savings_kwh})>"

    @property
    def savings_percent(self) -> float:
        if self.baseline_kwh == 0:
            return 0.0
        return (float(self.savings_kwh) / float(self.baseline_kwh)) * 100