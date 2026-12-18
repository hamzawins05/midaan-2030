from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "20261217_0004"
down_revision = "20261217_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            sa.text(
                """
                DO $$
                BEGIN
                    IF EXISTS (
                        SELECT 1 FROM pg_constraint WHERE conname = 'ck_users_ck_users_valid_role'
                    ) THEN
                        ALTER TABLE users DROP CONSTRAINT ck_users_ck_users_valid_role;
                    END IF;
                    IF EXISTS (
                        SELECT 1 FROM pg_constraint WHERE conname = 'ck_users_valid_role'
                    ) THEN
                        ALTER TABLE users DROP CONSTRAINT ck_users_valid_role;
                    END IF;
                    ALTER TABLE users
                        ADD CONSTRAINT ck_users_valid_role
                        CHECK (role IN ('fan', 'scanner', 'admin'));
                END
                $$;
                """
            )
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            sa.text(
                """
                DO $$
                BEGIN
                    UPDATE users SET role = 'fan' WHERE role = 'scanner';
                    IF EXISTS (
                        SELECT 1 FROM pg_constraint WHERE conname = 'ck_users_valid_role'
                    ) THEN
                        ALTER TABLE users DROP CONSTRAINT ck_users_valid_role;
                    END IF;
                    ALTER TABLE users
                        ADD CONSTRAINT ck_users_valid_role
                        CHECK (role IN ('fan', 'admin'));
                END
                $$;
                """
            )
        )
