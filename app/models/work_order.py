from datetime import datetime
from typing import List, Optional

from sqlalchemy import (
    Unicode,
    UnicodeText,
    ForeignKey,
    CheckConstraint,
    Index,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.db.types import UtcDateTime


class WorkOrder(Base):
    __tablename__ = "WorkOrders"
    __table_args__ = (
        CheckConstraint("closed_at IS NULL OR closed_at >= created_at", name="CK_WorkOrders_dates"),
        CheckConstraint("(status = N'closed' AND closed_at IS NOT NULL) OR (status <> N'closed' AND closed_at IS NULL)",
                        name="CK_WorkOrders_closed_state"),
        Index("IX_WorkOrders_assignee", "assigned_to", "status"),
        Index("IX_WorkOrders_creator", "created_by"),
        Index("IX_WorkOrders_status", "status", "created_at"),
        {"schema": "dbo"},
    )

    work_order_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    created_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("dbo.Users.user_id", ondelete="SET NULL"), nullable=True
    )
    assigned_to: Mapped[Optional[int]] = mapped_column(
        ForeignKey("dbo.Users.user_id", ondelete="NO ACTION"), nullable=True
    )
    status: Mapped[str] = mapped_column(Unicode(15), ForeignKey("dbo.WorkOrderStatuses.code"), default="new", nullable=False)
    description: Mapped[Optional[str]] = mapped_column(UnicodeText, nullable=True)
    resolution_note: Mapped[Optional[str]] = mapped_column(UnicodeText, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=func.sysutcdatetime(), nullable=False)
    closed_at: Mapped[Optional[datetime]] = mapped_column(UtcDateTime, nullable=True)

    incidents: Mapped[List["Incident"]] = relationship(
        back_populates="work_order", lazy="selectin", order_by="Incident.incident_id"
    )
    creator: Mapped[Optional["User"]] = relationship(
        back_populates="created_work_orders", foreign_keys=[created_by], lazy="selectin"
    )
    assignee: Mapped[Optional["User"]] = relationship(
        back_populates="assigned_work_orders", foreign_keys=[assigned_to], lazy="selectin"
    )

    @property
    def is_auto(self) -> bool:
        """Створено автоматично системою (при виявленні critical/high аварії), а не диспетчером."""
        return self.created_by is None

    @property
    def assignee_name(self) -> Optional[str]:
        eng = self.__dict__.get("assignee")
        return eng.full_name if eng else None

    @property
    def loaded_incidents(self) -> list:
        """Аварії наряду, якщо вже завантажені (без lazy-load в async)."""
        return list(self.__dict__.get("incidents") or [])

    @property
    def incident(self):
        """Головна аварія наряду: найкритичніша з незакритих (або перша) — для сумісності й посилань."""
        incs = self.loaded_incidents
        if not incs:
            return None
        rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        return min(incs, key=lambda i: (i.status == "resolved", rank.get(i.severity, 9), i.incident_id))

    @property
    def incident_id(self):
        inc = self.incident
        return inc.incident_id if inc is not None else None

    @property
    def incident_ids(self) -> list:
        return [i.incident_id for i in self.loaded_incidents]

    @property
    def incidents_total(self) -> int:
        return len(self.loaded_incidents)

    @property
    def incidents_open(self) -> int:
        return sum(1 for i in self.loaded_incidents if i.status != "resolved")

    def __repr__(self) -> str:
        return f"<WorkOrder(work_order_id={self.work_order_id}, incidents={self.incident_ids}, status='{self.status}')>"