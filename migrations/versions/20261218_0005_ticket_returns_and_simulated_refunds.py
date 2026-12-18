from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "20261218_0005"
down_revision = "20261217_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("refunds", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("requested_by_user_id", sa.Integer(), nullable=True)
        )
        batch_op.add_column(
            sa.Column(
                "simulation_mode",
                sa.String(length=32),
                nullable=False,
                server_default="simulated_only",
            )
        )
        batch_op.add_column(
            sa.Column(
                "currency",
                sa.String(length=8),
                nullable=False,
                server_default="USD",
            )
        )
        batch_op.add_column(
            sa.Column("original_amount_usd", sa.Numeric(10, 2), nullable=True)
        )
        batch_op.add_column(
            sa.Column("reason", sa.String(length=512), nullable=True)
        )
        batch_op.add_column(
            sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.create_index(
            "ix_refunds_requested_by_user_id",
            ["requested_by_user_id"],
            unique=False,
        )
        batch_op.create_foreign_key(
            "fk_refunds_requested_by_user_id_users",
            "users",
            ["requested_by_user_id"],
            ["id"],
        )
        batch_op.create_unique_constraint("uq_refunds_ticket_id", ["ticket_id"])
        batch_op.create_check_constraint(
            "valid_refund_amount_bounds",
            "original_amount_usd IS NULL OR (original_amount_usd > 0 AND refund_amount_usd <= original_amount_usd)",
        )
        batch_op.create_check_constraint(
            "simulated_refund_only",
            "simulation_mode = 'simulated_only'",
        )


def downgrade() -> None:
    with op.batch_alter_table("refunds", schema=None) as batch_op:
        batch_op.drop_constraint("simulated_refund_only", type_="check")
        batch_op.drop_constraint("valid_refund_amount_bounds", type_="check")
        batch_op.drop_constraint("uq_refunds_ticket_id", type_="unique")
        batch_op.drop_constraint("fk_refunds_requested_by_user_id_users", type_="foreignkey")
        batch_op.drop_index("ix_refunds_requested_by_user_id")
        batch_op.drop_column("processed_at")
        batch_op.drop_column("reason")
        batch_op.drop_column("original_amount_usd")
        batch_op.drop_column("currency")
        batch_op.drop_column("simulation_mode")
        batch_op.drop_column("requested_by_user_id")