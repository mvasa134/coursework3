from sqlalchemy import Boolean, CheckConstraint, SmallInteger, Unicode
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class Severity(Base):
    __tablename__ = "Severities"
    __table_args__ = {"schema": "dbo"}
    code: Mapped[str] = mapped_column(Unicode(10), primary_key=True)
    title_uk: Mapped[str] = mapped_column(Unicode(60), nullable=False)
    severity_rank: Mapped[int] = mapped_column(SmallInteger, unique=True, nullable=False)


class IncidentType(Base):
    __tablename__ = "IncidentTypes"
    __table_args__ = (
        CheckConstraint("category IN (N'power', N'luminaire', N'link')", name="CK_IncidentTypes_category"),
        {"schema": "dbo"},
    )
    code: Mapped[str] = mapped_column(Unicode(50), primary_key=True)
    title_uk: Mapped[str] = mapped_column(Unicode(60), nullable=False)
    category: Mapped[str] = mapped_column(Unicode(15), nullable=False)
    auto_resolve: Mapped[bool] = mapped_column(Boolean, nullable=False)
    rule_uk: Mapped[str] = mapped_column(Unicode(200), nullable=False)


class IncidentStatus(Base):
    __tablename__ = "IncidentStatuses"
    __table_args__ = {"schema": "dbo"}
    code: Mapped[str] = mapped_column(Unicode(15), primary_key=True)
    title_uk: Mapped[str] = mapped_column(Unicode(60), nullable=False)
    is_final: Mapped[bool] = mapped_column(Boolean, nullable=False)
    sort_order: Mapped[int] = mapped_column(SmallInteger, nullable=False)


class WorkOrderStatus(Base):
    __tablename__ = "WorkOrderStatuses"
    __table_args__ = {"schema": "dbo"}
    code: Mapped[str] = mapped_column(Unicode(15), primary_key=True)
    title_uk: Mapped[str] = mapped_column(Unicode(60), nullable=False)
    is_final: Mapped[bool] = mapped_column(Boolean, nullable=False)
    sort_order: Mapped[int] = mapped_column(SmallInteger, nullable=False)


class LuminaireState(Base):
    __tablename__ = "LuminaireStates"
    __table_args__ = {"schema": "dbo"}
    code: Mapped[str] = mapped_column(Unicode(20), primary_key=True)
    title_uk: Mapped[str] = mapped_column(Unicode(60), nullable=False)


class ZoneMode(Base):
    __tablename__ = "ZoneModes"
    __table_args__ = {"schema": "dbo"}
    code: Mapped[str] = mapped_column(Unicode(20), primary_key=True)
    title_uk: Mapped[str] = mapped_column(Unicode(60), nullable=False)
