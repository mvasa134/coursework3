from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    Index,
    Unicode,
    Date,
    ForeignKey,
    CheckConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.db.types import UtcDateTime
class Report(Base):

    __tablename__ = "Reports"
    __table_args__ = (
        CheckConstraint("file_format IN (N'PDF', N'Excel')", name="CK_Reports_format"),
        CheckConstraint("period_to >= period_from", name="CK_Reports_period"),
        Index("IX_Reports_user", "user_id", "created_at"),
        {"schema": "dbo"},
    )

    report_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("dbo.Users.user_id", ondelete="CASCADE"), nullable=False
    )
    report_type: Mapped[str] = mapped_column(Unicode(50), nullable=False)
    period_from: Mapped[date] = mapped_column(Date, nullable=False)
    period_to: Mapped[date] = mapped_column(Date, nullable=False)
    file_format: Mapped[str] = mapped_column(Unicode(10), nullable=False)
    file_path: Mapped[Optional[str]] = mapped_column(Unicode(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=func.sysutcdatetime(), nullable=False)

    user: Mapped["User"] = relationship(back_populates="reports", lazy="selectin")

    def __repr__(self) -> str:
        return f"<Report(report_id={self.report_id}, type='{self.report_type}', period={self.period_from}..{self.period_to})>"