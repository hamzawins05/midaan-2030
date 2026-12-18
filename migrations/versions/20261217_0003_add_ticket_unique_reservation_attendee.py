from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "20261217_0003"
down_revision = "20261217_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("tickets"):
        existing_uqs = {uq["name"] for uq in inspector.get_unique_constraints("tickets")}
        if "uq_tickets_reservation_attendee_id" not in existing_uqs:
            op.create_unique_constraint(
                "uq_tickets_reservation_attendee_id",
                "tickets",
                ["reservation_attendee_id"],
            )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("tickets"):
        existing_uqs = {uq["name"] for uq in inspector.get_unique_constraints("tickets")}
        if "uq_tickets_reservation_attendee_id" in existing_uqs:
            op.drop_constraint(
                "uq_tickets_reservation_attendee_id",
                "tickets",
                type_="unique",
            )