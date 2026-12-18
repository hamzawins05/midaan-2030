"""Initial MIDAAN 2030 PostgreSQL schema."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "20261217_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(32), nullable=False, server_default="fan"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("role IN ('fan', 'admin')", name="ck_users_valid_role"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "attendee_profiles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("nationality_code", sa.String(8), nullable=False),
        sa.Column("identity_hmac_hash", sa.String(128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_attendee_profiles_user_id", "attendee_profiles", ["user_id"])
    op.create_index("ix_attendee_profiles_identity_hmac_hash", "attendee_profiles", ["identity_hmac_hash"], unique=True)

    op.create_table(
        "identity_verifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("attendee_profile_id", sa.Integer(), sa.ForeignKey("attendee_profiles.id"), nullable=False),
        sa.Column("provider_ref_token", sa.String(128), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("provider_ref_token", name="uq_identity_verifications_provider_ref_token"),
        sa.CheckConstraint(
            "status IN ('pending', 'verified', 'rejected', 'expired')",
            name="ck_identity_verifications_valid_verification_status",
        ),
    )
    op.create_index("ix_identity_verifications_attendee_profile_id", "identity_verifications", ["attendee_profile_id"])

    op.create_table(
        "teams",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(16), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("data_origin", sa.String(32), nullable=False, server_default="demo_reference"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("code", name="uq_teams_code"),
    )

    op.create_table(
        "stadiums",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("city", sa.String(80), nullable=False),
        sa.Column("reported_net_capacity", sa.Integer(), nullable=False),
        sa.Column("data_origin", sa.String(32), nullable=False, server_default="demo_reference"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("reported_net_capacity >= 0", name="ck_stadiums_non_negative_capacity"),
    )
    op.create_index("ix_stadiums_city", "stadiums", ["city"])

    op.create_table(
        "matches",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("match_code", sa.String(32), nullable=False),
        sa.Column("stadium_id", sa.Integer(), sa.ForeignKey("stadiums.id"), nullable=False),
        sa.Column("home_team_id", sa.Integer(), sa.ForeignKey("teams.id"), nullable=False),
        sa.Column("away_team_id", sa.Integer(), sa.ForeignKey("teams.id"), nullable=False),
        sa.Column("stage", sa.String(48), nullable=False),
        sa.Column("kickoff_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_high_demand_demo", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("data_origin", sa.String(32), nullable=False, server_default="demo_reference"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("match_code", name="uq_matches_match_code"),
        sa.CheckConstraint("home_team_id <> away_team_id", name="ck_matches_distinct_teams"),
    )
    op.create_index("ix_matches_stadium_id", "matches", ["stadium_id"])

    op.create_table(
        "ticket_categories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id"), nullable=False),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("demo_price_usd", sa.Numeric(10, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("match_id", "code", name="uq_ticket_categories_match_category_code"),
        sa.CheckConstraint("code IN ('Standard', 'Premium', 'VIP')", name="ck_ticket_categories_valid_category_code"),
        sa.CheckConstraint("demo_price_usd >= 0", name="ck_ticket_categories_non_negative_price"),
    )
    op.create_index("ix_ticket_categories_match_id", "ticket_categories", ["match_id"])

    op.create_table(
        "ticket_inventory",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id"), nullable=False),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("ticket_categories.id"), nullable=False),
        sa.Column("total_allocatable", sa.Integer(), nullable=False),
        sa.Column("available_count", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("match_id", "category_id", name="uq_ticket_inventory_inventory_match_category"),
        sa.CheckConstraint("total_allocatable >= 0", name="ck_ticket_inventory_non_negative_total"),
        sa.CheckConstraint("available_count >= 0", name="ck_ticket_inventory_non_negative_available"),
        sa.CheckConstraint("available_count <= total_allocatable", name="ck_ticket_inventory_available_le_total"),
    )
    op.create_index("ix_ticket_inventory_match_id", "ticket_inventory", ["match_id"])

    op.create_table(
        "reservations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("purchaser_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id"), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending_payment"),
        sa.Column("total_amount_usd", sa.Numeric(10, 2), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('pending_payment', 'confirmed', 'expired', 'cancelled', 'partially_refunded', 'refunded')",
            name="ck_reservations_valid_reservation_status",
        ),
        sa.CheckConstraint("total_amount_usd >= 0", name="ck_reservations_non_negative_reservation_total"),
    )
    op.create_index("ix_reservations_purchaser_user_id", "reservations", ["purchaser_user_id"])
    op.create_index("ix_reservations_match_id", "reservations", ["match_id"])

    op.create_table(
        "reservation_attendees",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("reservation_id", sa.Integer(), sa.ForeignKey("reservations.id"), nullable=False),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("ticket_categories.id"), nullable=False),
        sa.Column("attendee_profile_id", sa.Integer(), sa.ForeignKey("attendee_profiles.id"), nullable=False),
        sa.Column("unit_price_usd", sa.Numeric(10, 2), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="reserved"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('reserved', 'issued', 'returned', 'transferred', 'cancelled')",
            name="ck_reservation_attendees_valid_res_attendee_status",
        ),
        sa.CheckConstraint("unit_price_usd >= 0", name="ck_reservation_attendees_non_negative_unit_price"),
    )
    op.create_index("ix_reservation_attendees_reservation_id", "reservation_attendees", ["reservation_id"])
    op.create_index("ix_reservation_attendees_attendee_profile_id", "reservation_attendees", ["attendee_profile_id"])

    op.create_table(
        "identity_match_claims",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("attendee_profile_id", sa.Integer(), sa.ForeignKey("attendee_profiles.id"), nullable=False),
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id"), nullable=False),
        sa.Column("reservation_id", sa.Integer(), sa.ForeignKey("reservations.id"), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('active', 'released', 'consumed')", name="ck_identity_match_claims_valid_claim_status"),
    )
    op.create_index(
        "uq_active_claim_per_attendee_match",
        "identity_match_claims",
        ["attendee_profile_id", "match_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )

    op.create_table(
        "payments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("reservation_id", sa.Integer(), sa.ForeignKey("reservations.id"), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("simulation_mode", sa.String(32), nullable=False, server_default="simulated_only"),
        sa.Column("amount_usd", sa.Numeric(10, 2), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="initiated"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("idempotency_key", name="uq_payments_idempotency_key"),
        sa.CheckConstraint("simulation_mode = 'simulated_only'", name="ck_payments_simulated_payment_only"),
        sa.CheckConstraint(
            "status IN ('initiated', 'succeeded', 'failed', 'partially_refunded', 'refunded')",
            name="ck_payments_valid_payment_status",
        ),
        sa.CheckConstraint("amount_usd >= 0", name="ck_payments_non_negative_payment_amount"),
    )
    op.create_index("ix_payments_reservation_id", "payments", ["reservation_id"])

    op.create_table(
        "tickets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ticket_code", sa.String(64), nullable=False),
        sa.Column("reservation_attendee_id", sa.Integer(), sa.ForeignKey("reservation_attendees.id"), nullable=False),
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id"), nullable=False),
        sa.Column("attendee_profile_id", sa.Integer(), sa.ForeignKey("attendee_profiles.id"), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="reserved"),
        sa.Column("qr_nonce", sa.String(128), nullable=False),
        sa.Column("qr_signature", sa.String(256), nullable=False),
        sa.Column("qr_active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("ticket_code", name="uq_tickets_ticket_code"),
        sa.UniqueConstraint("qr_nonce", name="uq_tickets_qr_nonce"),
        sa.CheckConstraint(
            "status IN ('reserved', 'active', 'used', 'returned', 'transferred', 'voided')",
            name="ck_tickets_valid_ticket_status",
        ),
    )
    op.create_index("ix_tickets_match_id", "tickets", ["match_id"])
    op.create_index("ix_tickets_attendee_profile_id", "tickets", ["attendee_profile_id"])
    op.create_index(
        "uq_active_ticket_per_attendee_match",
        "tickets",
        ["match_id", "attendee_profile_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active' AND qr_active = true"),
    )

    op.create_table(
        "ticket_transfers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ticket_id", sa.Integer(), sa.ForeignKey("tickets.id"), nullable=False),
        sa.Column("from_attendee_id", sa.Integer(), sa.ForeignKey("attendee_profiles.id"), nullable=False),
        sa.Column("to_attendee_id", sa.Integer(), sa.ForeignKey("attendee_profiles.id"), nullable=False),
        sa.Column("previous_qr_nonce", sa.String(128), nullable=False),
        sa.Column("new_qr_nonce", sa.String(128), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="completed"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("from_attendee_id <> to_attendee_id", name="ck_ticket_transfers_distinct_transfer_attendees"),
        sa.CheckConstraint("status IN ('completed', 'rejected')", name="ck_ticket_transfers_valid_transfer_status"),
    )
    op.create_index("ix_ticket_transfers_ticket_id", "ticket_transfers", ["ticket_id"])

    op.create_table(
        "refunds",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ticket_id", sa.Integer(), sa.ForeignKey("tickets.id"), nullable=False),
        sa.Column("payment_id", sa.Integer(), sa.ForeignKey("payments.id"), nullable=False),
        sa.Column("return_operation_key", sa.String(128), nullable=False),
        sa.Column("policy_code", sa.String(64), nullable=False),
        sa.Column("refund_amount_usd", sa.Numeric(10, 2), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="processed"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("return_operation_key", name="uq_refunds_return_operation_key"),
        sa.CheckConstraint("refund_amount_usd > 0", name="ck_refunds_positive_refund_amount"),
        sa.CheckConstraint("status IN ('approved', 'processed', 'rejected')", name="ck_refunds_valid_refund_status"),
    )
    op.create_index("ix_refunds_ticket_id", "refunds", ["ticket_id"])
    op.create_index("ix_refunds_payment_id", "refunds", ["payment_id"])

    op.create_table(
        "qr_validations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ticket_id", sa.Integer(), sa.ForeignKey("tickets.id"), nullable=False),
        sa.Column("gate_code", sa.String(64), nullable=False),
        sa.Column("outcome", sa.String(32), nullable=False),
        sa.Column("scanned_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "outcome IN ('admitted', 'duplicate_entry', 'invalid_or_inactive_qr', 'wrong_match')",
            name="ck_qr_validations_valid_qr_outcome",
        ),
    )
    op.create_index("ix_qr_validations_ticket_id", "qr_validations", ["ticket_id"])
    op.create_index(
        "uq_single_admission_per_ticket",
        "qr_validations",
        ["ticket_id"],
        unique=True,
        postgresql_where=sa.text("outcome = 'admitted'"),
    )

    op.create_table(
        "fraud_assessments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("reservation_id", sa.Integer(), sa.ForeignKey("reservations.id"), nullable=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("model_version", sa.String(128), nullable=False),
        sa.Column("data_origin", sa.String(32), nullable=False, server_default="synthetic_demo"),
        sa.Column("suspicious_probability", sa.Numeric(8, 6), nullable=False),
        sa.Column("risk_category", sa.String(16), nullable=False),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("reviewed_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("data_origin = 'synthetic_demo'", name="ck_fraud_assessments_fraud_synthetic_demo_origin"),
        sa.CheckConstraint("suspicious_probability >= 0 AND suspicious_probability <= 1", name="ck_fraud_assessments_prob_0_to_1"),
        sa.CheckConstraint("risk_category IN ('Low', 'Medium', 'High')", name="ck_fraud_assessments_valid_risk_category"),
        sa.CheckConstraint(
            "review_status IN ('pending', 'confirmed_suspicious', 'not_suspicious')",
            name="ck_fraud_assessments_valid_review_status",
        ),
    )

    op.create_table(
        "demand_forecasts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id"), nullable=True),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("ticket_categories.id"), nullable=True),
        sa.Column("model_version", sa.String(128), nullable=False),
        sa.Column("data_origin", sa.String(32), nullable=False, server_default="simulated_demo"),
        sa.Column("predicted_potential_demand", sa.Numeric(12, 2), nullable=False),
        sa.Column("reported_stadium_capacity", sa.Numeric(12, 2), nullable=False),
        sa.Column("capacity_pressure_ratio", sa.Numeric(10, 4), nullable=True),
        sa.Column("estimated_unmet_demand", sa.Numeric(12, 2), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("data_origin = 'simulated_demo'", name="ck_demand_forecasts_demand_simulated_demo_origin"),
        sa.CheckConstraint("predicted_potential_demand >= 0", name="ck_demand_forecasts_non_negative_potential_demand"),
        sa.CheckConstraint("reported_stadium_capacity >= 0", name="ck_demand_forecasts_non_negative_forecast_capacity"),
    )

    op.create_table(
        "ai_conversations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("scope", sa.String(16), nullable=False),
        sa.Column("prompt_text", sa.Text(), nullable=False),
        sa.Column("response_text", sa.Text(), nullable=False),
        sa.Column("tools_invoked_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("scope IN ('fan', 'admin')", name="ck_ai_conversations_valid_ai_scope"),
    )
    op.create_index("ix_ai_conversations_user_id", "ai_conversations", ["user_id"])

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("actor_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("entity_type", sa.String(64), nullable=False),
        sa.Column("entity_id", sa.String(64), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("details_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audit_logs_actor_user_id", "audit_logs", ["actor_user_id"])
    op.create_index("ix_audit_logs_entity_type", "audit_logs", ["entity_type"])


def downgrade() -> None:
    op.drop_table("audit_logs")
    op.drop_table("ai_conversations")
    op.drop_table("demand_forecasts")
    op.drop_table("fraud_assessments")
    op.drop_table("qr_validations")
    op.drop_table("refunds")
    op.drop_table("ticket_transfers")
    op.drop_table("tickets")
    op.drop_table("payments")
    op.drop_table("identity_match_claims")
    op.drop_table("reservation_attendees")
    op.drop_table("reservations")
    op.drop_table("ticket_inventory")
    op.drop_table("ticket_categories")
    op.drop_table("matches")
    op.drop_table("stadiums")
    op.drop_table("teams")
    op.drop_table("identity_verifications")
    op.drop_table("attendee_profiles")
    op.drop_table("users")
