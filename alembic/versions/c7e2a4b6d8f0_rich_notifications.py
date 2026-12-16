"""Сповіщення: тип події, заголовок, посилання, причина помилки; довші повідомлення й адреси каналів.

* Notifications.event_type / title / link / error, message NVARCHAR(1000), incident_id NULL (тестові сповіщення)
* UserChannels.address NVARCHAR(1000) — підписка Web Push (JSON) довша за 255 символів
* UserTokens.purpose: + 'telegram' (одноразовий код підключення Telegram-бота)

Revision ID: c7e2a4b6d8f0
Revises: b3d5f7a9c1e2
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c7e2a4b6d8f0"
down_revision: Union[str, Sequence[str], None] = "b3d5f7a9c1e2"
branch_labels = None
depends_on = None


def _incident_fk_and_index(drop: bool) -> None:
    if drop:
        op.execute("IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_Notifications_incident') "
                   "DROP INDEX IX_Notifications_incident ON dbo.Notifications")
        op.execute("IF OBJECT_ID(N'dbo.FK_Notifications_incident_id', N'F') IS NOT NULL "
                   "ALTER TABLE dbo.Notifications DROP CONSTRAINT FK_Notifications_incident_id")
    else:
        op.create_foreign_key(
            "FK_Notifications_incident_id", "Notifications", "Incidents", ["incident_id"], ["incident_id"],
            source_schema="dbo", referent_schema="dbo", ondelete="CASCADE",
        )
        op.create_index("IX_Notifications_incident", "Notifications", ["incident_id"], schema="dbo")


def _purpose_ck(values: str) -> None:
    op.execute("IF OBJECT_ID(N'dbo.CK_UserTokens_purpose', N'C') IS NOT NULL "
               "ALTER TABLE dbo.UserTokens DROP CONSTRAINT CK_UserTokens_purpose")
    op.execute(f"ALTER TABLE dbo.UserTokens ADD CONSTRAINT CK_UserTokens_purpose CHECK (purpose IN ({values}))")


def upgrade() -> None:
    _purpose_ck("N'activate', N'reset', N'telegram'")
    _incident_fk_and_index(drop=True)
    op.alter_column("Notifications", "incident_id", existing_type=sa.BigInteger(), nullable=True, schema="dbo")
    _incident_fk_and_index(drop=False)
    op.alter_column("Notifications", "message", existing_type=sa.Unicode(500), type_=sa.Unicode(1000),
                    existing_nullable=False, schema="dbo")
    op.add_column("Notifications", sa.Column("event_type", sa.Unicode(30), nullable=True), schema="dbo")
    op.add_column("Notifications", sa.Column("title", sa.Unicode(200), nullable=True), schema="dbo")
    op.add_column("Notifications", sa.Column("link", sa.Unicode(300), nullable=True), schema="dbo")
    op.add_column("Notifications", sa.Column("error", sa.Unicode(300), nullable=True), schema="dbo")
    op.alter_column("UserChannels", "address", existing_type=sa.Unicode(255), type_=sa.Unicode(1000),
                    existing_nullable=False, schema="dbo")


def downgrade() -> None:
    op.execute("DELETE FROM dbo.UserTokens WHERE purpose = N'telegram'")
    _purpose_ck("N'activate', N'reset'")
    op.execute("DELETE FROM dbo.UserChannels WHERE LEN(address) > 255")
    op.alter_column("UserChannels", "address", existing_type=sa.Unicode(1000), type_=sa.Unicode(255),
                    existing_nullable=False, schema="dbo")
    for col in ("error", "link", "title", "event_type"):
        op.drop_column("Notifications", col, schema="dbo")
    op.execute("UPDATE dbo.Notifications SET message = LEFT(message, 500)")
    op.alter_column("Notifications", "message", existing_type=sa.Unicode(1000), type_=sa.Unicode(500),
                    existing_nullable=False, schema="dbo")
    op.execute("DELETE FROM dbo.Notifications WHERE incident_id IS NULL")
    _incident_fk_and_index(drop=True)
    op.alter_column("Notifications", "incident_id", existing_type=sa.BigInteger(), nullable=False, schema="dbo")
    _incident_fk_and_index(drop=False)
