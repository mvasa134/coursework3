from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Unicode,
    UnicodeText,
    ForeignKey,
    Index,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.db.types import UtcDateTime


class AuditLog(Base):
    __tablename__ = "AuditLog"
    __table_args__ = (
        Index("IX_AuditLog_user_time", "user_id", "created_at"),
        Index("IX_AuditLog_time", "created_at"),
        Index("IX_AuditLog_entity", "entity_name", "entity_id"),
        {"schema": "dbo"},
    )

    audit_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("dbo.Users.user_id", ondelete="NO ACTION"), nullable=True
    )
    action_type: Mapped[str] = mapped_column(Unicode(50), nullable=False)
    entity_name: Mapped[Optional[str]] = mapped_column(Unicode(50), nullable=True)
    entity_id: Mapped[Optional[int]] = mapped_column(nullable=True)
    details: Mapped[Optional[str]] = mapped_column(UnicodeText, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=func.sysutcdatetime(), nullable=False)

    user: Mapped[Optional["User"]] = relationship(back_populates="audit_logs", lazy="selectin")

    def __repr__(self) -> str:
        return f"<AuditLog(audit_id={self.audit_id}, action='{self.action_type}', user_id={self.user_id})>"