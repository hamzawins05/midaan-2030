from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "20261217_0002"
down_revision = "20261217_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    res_cols = {c["name"] for c in inspector.get_columns("reservations")}
    if "inventory_restored" not in res_cols:
        op.add_column(
            "reservations",
            sa.Column(
                "inventory_restored",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("false"),
            ),
        )

    if not inspector.has_table("reservation_idempotency_keys"):
        op.create_table(
            "reservation_idempotency_keys",
            sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("idempotency_key", sa.String(length=128), nullable=False),
            sa.Column("request_hash", sa.String(length=64), nullable=False),
            sa.Column("reservation_id", sa.Integer(), sa.ForeignKey("reservations.id"), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.UniqueConstraint(
                "user_id",
                "idempotency_key",
                name="uq_reservation_idempotency_user_key",
            ),
        )
        op.create_index(
            "ix_reservation_idempotency_keys_user_id",
            "reservation_idempotency_keys",
            ["user_id"],
            unique=False,
        )
        op.create_index(
            "ix_reservation_idempotency_keys_reservation_id",
            "reservation_idempotency_keys",
            ["reservation_id"],
            unique=False,
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if inspector.has_table("reservation_idempotency_keys"):
        existing_indexes = {idx["name"] for idx in inspector.get_indexes("reservation_idempotency_keys")}
        if "ix_reservation_idempotency_keys_reservation_id" in existing_indexes:
            op.drop_index(
                "ix_reservation_idempotency_keys_reservation_id",
                table_name="reservation_idempotency_keys",
            )
        if "ix_reservation_idempotency_keys_user_id" in existing_indexes:
            op.drop_index(
                "ix_reservation_idempotency_keys_user_id",
                table_name="reservation_idempotency_keys",
            )
        op.drop_table("reservation_idempotency_keys")

    if inspector.has_table("reservations"):
        res_cols = {c["name"] for c in inspector.get_columns("reservations")}
        if "inventory_restored" in res_cols:
            op.drop_column("reservations", "inventory_restored")