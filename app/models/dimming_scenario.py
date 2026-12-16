from datetime import date, time
from typing import Optional, List

from sqlalchemy import (
    Unicode,
    UnicodeText,
    Date,
    Time,
    Boolean,
    SmallInteger,
    Integer,
    ForeignKey,
    UniqueConstraint,
    CheckConstraint,
    Index,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


class DimmingScenario(Base):
    __tablename__ = "DimmingScenarios"
    __table_args__ = (
        UniqueConstraint("scenario_name", name="UQ_DimmingScenarios_scenario_name"),
        CheckConstraint("wave_boost_pct IS NULL OR wave_boost_pct BETWEEN 0 AND 100", name="CK_Scenarios_wave"),
        CheckConstraint("wave_duration_sec IS NULL OR wave_duration_sec > 0", name="CK_Scenarios_wave_dur"),
        {"schema": "dbo"},
    )

    scenario_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    scenario_name: Mapped[str] = mapped_column(Unicode(100), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(UnicodeText, nullable=True)
    wave_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    wave_boost_pct: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    wave_duration_sec: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    wave_luminaires_count: Mapped[int] = mapped_column(SmallInteger, default=3, server_default="3", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("dbo.Users.user_id", ondelete="SET NULL"), nullable=True
    )

    creator: Mapped[Optional["User"]] = relationship(
        back_populates="created_scenarios", foreign_keys=[created_by], lazy="selectin"
    )
    rules: Mapped[List["ScenarioRule"]] = relationship(
        back_populates="scenario", lazy="select", cascade="all, delete-orphan", passive_deletes=True
    )
    zone_assignments: Mapped[List["ZoneScenario"]] = relationship(
        back_populates="scenario", lazy="select", cascade="all, delete-orphan", passive_deletes=True
    )

    def __repr__(self) -> str:
        return f"<DimmingScenario(scenario_id={self.scenario_id}, name='{self.scenario_name}', active={self.is_active})>"


class ScenarioRule(Base):
    __tablename__ = "ScenarioRules"
    __table_args__ = (
        CheckConstraint("time_basis IN (N'fixed', N'sunset', N'sunrise')", name="CK_Rules_basis"),
        CheckConstraint("brightness_pct BETWEEN 0 AND 100", name="CK_Rules_brightness"),
        Index("IX_Rules_scenario", "scenario_id"),
        {"schema": "dbo"},
    )

    rule_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    scenario_id: Mapped[int] = mapped_column(
        ForeignKey("dbo.DimmingScenarios.scenario_id", ondelete="CASCADE"), nullable=False
    )
    time_basis: Mapped[str] = mapped_column(Unicode(10), default="fixed", nullable=False)
    start_time: Mapped[Optional[time]] = mapped_column(Time, nullable=True)
    end_time: Mapped[Optional[time]] = mapped_column(Time, nullable=True)
    offset_min: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    brightness_pct: Mapped[int] = mapped_column(SmallInteger, nullable=False)

    scenario: Mapped["DimmingScenario"] = relationship(back_populates="rules", lazy="selectin")

    def __repr__(self) -> str:
        return f"<ScenarioRule(rule_id={self.rule_id}, scenario_id={self.scenario_id}, basis='{self.time_basis}', brightness={self.brightness_pct}%)>"


class ZoneScenario(Base):
    __tablename__ = "ZoneScenarios"
    __table_args__ = (
        CheckConstraint("valid_to IS NULL OR valid_to >= valid_from", name="CK_ZoneScenarios_dates"),
        {"schema": "dbo"},
    )

    zone_id: Mapped[int] = mapped_column(
        ForeignKey("dbo.Zones.zone_id", ondelete="CASCADE"), primary_key=True, nullable=False
    )
    scenario_id: Mapped[int] = mapped_column(
        ForeignKey("dbo.DimmingScenarios.scenario_id", ondelete="CASCADE"), primary_key=True, nullable=False
    )
    valid_from: Mapped[date] = mapped_column(Date, primary_key=True, nullable=False)
    valid_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    zone: Mapped["Zone"] = relationship(back_populates="zone_scenarios", lazy="selectin")
    scenario: Mapped["DimmingScenario"] = relationship(back_populates="zone_assignments", lazy="selectin")

    def __repr__(self) -> str:
        return f"<ZoneScenario(zone_id={self.zone_id}, scenario_id={self.scenario_id}, from={self.valid_from}, to={self.valid_to})>"