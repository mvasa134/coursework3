from datetime import datetime
from typing import Optional, List

from sqlalchemy import (
    Index,
    Unicode,
    UnicodeText,
    DECIMAL,
    ForeignKey,
    CheckConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.db.types import UtcDateTime

class Threshold(Base):
    __tablename__ = "Thresholds"
    __table_args__ = (
        CheckConstraint(
            "parameter_name IN (N'voltage', N'current', N'power', N'temperature')",
            name="CK_Thresholds_param",
        ),
        CheckConstraint(
            "min_value IS NULL OR max_value IS NULL OR min_value <= max_value",
            name="CK_Thresholds_min_le_max",
        ),
        Index("IX_Thresholds_updated_by", "updated_by"),
        Index("IX_Thresholds_severity", "severity"),
        CheckConstraint(
            "min_value IS NOT NULL OR max_value IS NOT NULL",
            name="CK_Thresholds_range",
        ),
        {"schema": "dbo"},
    )

    threshold_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    parameter_name: Mapped[str] = mapped_column(Unicode(20), nullable=False)
    min_value: Mapped[Optional[float]] = mapped_column(DECIMAL(10, 3), nullable=True)
    max_value: Mapped[Optional[float]] = mapped_column(DECIMAL(10, 3), nullable=True)
    severity: Mapped[str] = mapped_column(Unicode(10), ForeignKey("dbo.Severities.code"), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(UnicodeText, nullable=True)
    updated_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("dbo.Users.user_id", ondelete="SET NULL"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=func.sysutcdatetime(), nullable=False)

    updater: Mapped[Optional["User"]] = relationship(
        back_populates="updated_thresholds", foreign_keys=[updated_by], lazy="selectin"
    )
    incidents: Mapped[List["Incident"]] = relationship(back_populates="threshold", lazy="select")

    def __repr__(self) -> str:
        return f"<Threshold(threshold_id={self.threshold_id}, param='{self.parameter_name}', severity='{self.severity}')>"

    def check_value(self, value: float) -> bool:
        if self.min_value is not None and value < float(self.min_value):
            return True
        if self.max_value is not None and value > float(self.max_value):
            return True
        return False