"""Активація облікових записів та скидання пароля через email.

* Users.email_verified_at, Users.password_changed_at
* існуючі користувачі вважаються підтвердженими (щоб нікого не заблокувати після оновлення)
* унікальний email (фільтрований індекс; створюється, лише якщо немає дублікатів)
* таблиця dbo.UserTokens (у БД — лише SHA-256 від токена)

Revision ID: a9c4d2e7f1b0
Revises: f8b9c0d1e2a3
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a9c4d2e7f1b0"
down_revision: Union[str, Sequence[str], None] = "f8b9c0d1e2a3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("Users", sa.Column("email_verified_at", sa.DateTime(), nullable=True), schema="dbo")
    op.add_column("Users", sa.Column("password_changed_at", sa.DateTime(), nullable=True), schema="dbo")
    op.execute("UPDATE dbo.Users SET email_verified_at = created_at WHERE email_verified_at IS NULL")
    op.execute(
        """
        IF NOT EXISTS (
            SELECT email FROM dbo.Users WHERE email IS NOT NULL GROUP BY email HAVING COUNT(*) > 1
        )
            CREATE UNIQUE INDEX UX_Users_email ON dbo.Users(email) WHERE email IS NOT NULL
        """
    )

    op.create_table(
        "UserTokens",
        sa.Column("token_id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("purpose", sa.NVARCHAR(20), nullable=False),
        sa.Column("token_hash", sa.NVARCHAR(64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("SYSUTCDATETIME()")),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("used_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("token_id", name="PK_UserTokens"),
        sa.ForeignKeyConstraint(["user_id"], ["dbo.Users.user_id"], name="FK_UserTokens_user_id", ondelete="CASCADE"),
        sa.UniqueConstraint("token_hash", name="UQ_UserTokens_token_hash"),
        sa.CheckConstraint("purpose IN (N'activate', N'reset')", name="CK_UserTokens_purpose"),
        schema="dbo",
    )
    op.create_index("IX_UserTokens_user_purpose", "UserTokens", ["user_id", "purpose"], schema="dbo")


def downgrade() -> None:
    op.drop_index("IX_UserTokens_user_purpose", table_name="UserTokens", schema="dbo")
    op.drop_table("UserTokens", schema="dbo")
    op.execute("IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'UX_Users_email') DROP INDEX UX_Users_email ON dbo.Users")
    op.drop_column("Users", "password_changed_at", schema="dbo")
    op.drop_column("Users", "email_verified_at", schema="dbo")
