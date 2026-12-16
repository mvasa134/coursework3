from datetime import datetime
from typing import Optional, List

from sqlalchemy import (
    Unicode,
    DECIMAL,
    ForeignKey,
    CheckConstraint,
    Index,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.db.types import UtcDateTime


class Incident(Base):
    __tablename__ = "Incidents"
    __table_args__ = (
        CheckConstraint("resolved_at IS NULL OR resolved_at >= detected_at", name="CK_Incidents_dates"),
        CheckConstraint("(status = N'resolved' AND resolved_at IS NOT NULL) OR (status <> N'resolved' AND resolved_at IS NULL)",
                        name="CK_Incidents_resolved_state"),
        CheckConstraint("closure_requested_at IS NULL OR closure_requested_at >= detected_at", name="CK_Incidents_closure_request"),
        Index("IX_Incidents_type", "incident_type", "detected_at"),
        Index("IX_Incidents_severity", "severity"),
        Index("IX_Incidents_threshold", "threshold_id"),
        Index("IX_Incidents_closure_by", "closure_requested_by"),
        Index("IX_Incidents_status", "status", "severity"),
        Index("IX_Incidents_lum", "luminaire_id", "detected_at"),
        Index("IX_Incidents_work_order", "work_order_id"),
        {"schema": "dbo"},
    )

    incident_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    luminaire_id: Mapped[int] = mapped_column(
        ForeignKey("dbo.Luminaires.luminaire_id", ondelete="NO ACTION")
    )
    threshold_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("dbo.Thresholds.threshold_id", ondelete="SET NULL"), nullable=True
    )
    work_order_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("dbo.WorkOrders.work_order_id", name="FK_Incidents_work_order_id"), nullable=True
    )
    incident_type: Mapped[str] = mapped_column(Unicode(50), ForeignKey("dbo.IncidentTypes.code"), nullable=False)
    severity: Mapped[str] = mapped_column(Unicode(10), ForeignKey("dbo.Severities.code"), nullable=False)
    status: Mapped[str] = mapped_column(Unicode(15), ForeignKey("dbo.IncidentStatuses.code"), default="open", nullable=False)
    measured_value: Mapped[Optional[float]] = mapped_column(DECIMAL(10, 3), nullable=True)
    detected_at: Mapped[datetime] = mapped_column(UtcDateTime, default=func.sysutcdatetime(), nullable=False)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(UtcDateTime, nullable=True)
    closure_requested_at: Mapped[Optional[datetime]] = mapped_column(UtcDateTime, nullable=True)
    closure_requested_by: Mapped[Optional[int]] = mapped_column(ForeignKey("dbo.Users.user_id"), nullable=True)
    closure_note: Mapped[Optional[str]] = mapped_column(Unicode(500), nullable=True)
    verification_note: Mapped[Optional[str]] = mapped_column(Unicode(500), nullable=True)

    luminaire: Mapped["Luminaire"] = relationship(back_populates="incidents", lazy="selectin")
    threshold: Mapped[Optional["Threshold"]] = relationship(back_populates="incidents", lazy="selectin")
    work_order: Mapped[Optional["WorkOrder"]] = relationship(back_populates="incidents", lazy="selectin")
    closure_requester: Mapped[Optional["User"]] = relationship(foreign_keys=[closure_requested_by], lazy="selectin")
    notifications: Mapped[List["Notification"]] = relationship(
        back_populates="incident", lazy="select", cascade="all, delete-orphan", passive_deletes=True
    )

    @property
    def _loaded_work_order(self):
        return self.__dict__.get("work_order")

    @property
    def work_order_size(self) -> int:
        wo = self._loaded_work_order
        return len(wo.__dict__.get("incidents") or []) if wo else 0

    @property
    def work_order_status(self) -> Optional[str]:
        wo = self._loaded_work_order
        return wo.status if wo else None

    @property
    def work_order_auto(self) -> bool:
        wo = self._loaded_work_order
        return bool(wo and wo.created_by is None)

    @property
    def closure_requested_by_name(self) -> Optional[str]:
        u = self.__dict__.get("closure_requester")
        return u.full_name if u else None

    @property
    def work_order_assigned_to(self) -> Optional[int]:
        wo = self._loaded_work_order
        return wo.assigned_to if wo else None

    @property
    def work_order_assignee_name(self) -> Optional[str]:
        wo = self._loaded_work_order
        eng = wo.__dict__.get("assignee") if wo else None
        return eng.full_name if eng else None

    def __repr__(self) -> str:
        return f"<Incident(incident_id={self.incident_id}, luminaire_id={self.luminaire_id}, type='{self.incident_type}', severity='{self.severity}', status='{self.status}')>"