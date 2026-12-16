"""Один наряд — кілька аварій: зв'язок переноситься в Incidents.work_order_id.

Revision ID: d4f6a8c0e2b1
Revises: c7e2a4b6d8f0
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d4f6a8c0e2b1"
down_revision: Union[str, Sequence[str], None] = "c7e2a4b6d8f0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("Incidents", sa.Column("work_order_id", sa.Integer(), nullable=True), schema="dbo")
    op.execute(
        "UPDATE i SET i.work_order_id = w.work_order_id "
        "FROM dbo.Incidents i JOIN dbo.WorkOrders w ON w.incident_id = i.incident_id"
    )
    op.drop_constraint("UQ_WorkOrders_incident_id", "WorkOrders", type_="unique", schema="dbo")
    op.drop_constraint("FK_WorkOrders_incident_id", "WorkOrders", type_="foreignkey", schema="dbo")
    op.drop_column("WorkOrders", "incident_id", schema="dbo")
    op.create_foreign_key("FK_Incidents_work_order_id", "Incidents", "WorkOrders", ["work_order_id"], ["work_order_id"],
                          source_schema="dbo", referent_schema="dbo")
    op.create_index("IX_Incidents_work_order", "Incidents", ["work_order_id"], schema="dbo")


def downgrade() -> None:
    op.add_column("WorkOrders", sa.Column("incident_id", sa.BigInteger(), nullable=True), schema="dbo")
    op.execute(
        "UPDATE w SET w.incident_id = x.iid FROM dbo.WorkOrders w "
        "JOIN (SELECT work_order_id, MIN(incident_id) AS iid FROM dbo.Incidents "
        "      WHERE work_order_id IS NOT NULL GROUP BY work_order_id) x ON x.work_order_id = w.work_order_id"
    )
    op.execute("DELETE FROM dbo.WorkOrders WHERE incident_id IS NULL")
    op.drop_index("IX_Incidents_work_order", "Incidents", schema="dbo")
    op.drop_constraint("FK_Incidents_work_order_id", "Incidents", type_="foreignkey", schema="dbo")
    op.drop_column("Incidents", "work_order_id", schema="dbo")
    op.alter_column("WorkOrders", "incident_id", existing_type=sa.BigInteger(), nullable=False, schema="dbo")
    op.create_unique_constraint("UQ_WorkOrders_incident_id", "WorkOrders", ["incident_id"], schema="dbo")
    op.create_foreign_key("FK_WorkOrders_incident_id", "WorkOrders", "Incidents", ["incident_id"], ["incident_id"],
                          source_schema="dbo", referent_schema="dbo", ondelete="CASCADE")
