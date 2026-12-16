"""Закриття аварій лише після підтвердження телеметрією.

* статус аварії / наряду «verifying» (запит на закриття, чекаємо телеметрію)
* Incidents.closure_requested_at / closure_requested_by / closure_note / verification_note

Revision ID: b3d5f7a9c1e2
Revises: a9c4d2e7f1b0
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b3d5f7a9c1e2"
down_revision: Union[str, Sequence[str], None] = "a9c4d2e7f1b0"
branch_labels = None
depends_on = None


def _replace_ck(table: str, name: str, expr: str) -> None:
    op.execute(f"IF OBJECT_ID(N'dbo.{name}', N'C') IS NOT NULL ALTER TABLE dbo.{table} DROP CONSTRAINT {name}")
    op.execute(f"ALTER TABLE dbo.{table} ADD CONSTRAINT {name} CHECK ({expr})")


def upgrade() -> None:
    op.add_column("Incidents", sa.Column("closure_requested_at", sa.DateTime(), nullable=True), schema="dbo")
    op.add_column("Incidents", sa.Column("closure_requested_by", sa.Integer(), nullable=True), schema="dbo")
    op.add_column("Incidents", sa.Column("closure_note", sa.Unicode(500), nullable=True), schema="dbo")
    op.add_column("Incidents", sa.Column("verification_note", sa.Unicode(500), nullable=True), schema="dbo")
    op.create_foreign_key(
        "FK_Incidents_closure_user", "Incidents", "Users", ["closure_requested_by"], ["user_id"],
        source_schema="dbo", referent_schema="dbo",
    )
    _replace_ck("Incidents", "CK_Incidents_status", "status IN (N'open', N'in_progress', N'verifying', N'resolved')")
    _replace_ck("WorkOrders", "CK_WorkOrders_status", "status IN (N'new', N'assigned', N'in_progress', N'verifying', N'closed')")


def downgrade() -> None:
    op.execute("UPDATE dbo.Incidents SET status = N'in_progress' WHERE status = N'verifying'")
    op.execute("UPDATE dbo.WorkOrders SET status = N'in_progress' WHERE status = N'verifying'")
    _replace_ck("Incidents", "CK_Incidents_status", "status IN (N'open', N'in_progress', N'resolved')")
    _replace_ck("WorkOrders", "CK_WorkOrders_status", "status IN (N'new', N'assigned', N'in_progress', N'closed')")
    op.drop_constraint("FK_Incidents_closure_user", "Incidents", schema="dbo", type_="foreignkey")
    for col in ("verification_note", "closure_note", "closure_requested_by", "closure_requested_at"):
        op.drop_column("Incidents", col, schema="dbo")
