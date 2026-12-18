from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from sqlalchemy import (
    text,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.db.base import Base, TimestampMixin, utc_now


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="fan", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    attendee_profiles: Mapped[list[AttendeeProfile]] = relationship(back_populates="user")

    __table_args__ = (
        CheckConstraint("role IN ('fan', 'scanner', 'admin')", name="valid_role"),
    )


class AttendeeProfile(Base, TimestampMixin):
    __tablename__ = "attendee_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True, nullable=True)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    nationality_code: Mapped[str] = mapped_column(String(8), nullable=False)
    identity_hmac_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)

    user: Mapped[User | None] = relationship(back_populates="attendee_profiles")
    verifications: Mapped[list[IdentityVerification]] = relationship(back_populates="attendee_profile")


class IdentityVerification(Base, TimestampMixin):
    __tablename__ = "identity_verifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    attendee_profile_id: Mapped[int] = mapped_column(
        ForeignKey("attendee_profiles.id"), index=True, nullable=False
    )
    provider_ref_token: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    attendee_profile: Mapped[AttendeeProfile] = relationship(back_populates="verifications")

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'verified', 'rejected', 'expired')",
            name="valid_verification_status",
        ),
    )


class Team(Base, TimestampMixin):
    __tablename__ = "teams"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    data_origin: Mapped[str] = mapped_column(String(32), default="demo_reference", nullable=False)


class Stadium(Base, TimestampMixin):
    __tablename__ = "stadiums"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    city: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    reported_net_capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    data_origin: Mapped[str] = mapped_column(String(32), default="demo_reference", nullable=False)

    __table_args__ = (
        CheckConstraint("reported_net_capacity >= 0", name="non_negative_capacity"),
    )


class Match(Base, TimestampMixin):
    __tablename__ = "matches"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    stadium_id: Mapped[int] = mapped_column(ForeignKey("stadiums.id"), index=True, nullable=False)
    home_team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), nullable=False)
    away_team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), nullable=False)
    stage: Mapped[str] = mapped_column(String(48), nullable=False)
    kickoff_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_high_demand_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    data_origin: Mapped[str] = mapped_column(String(32), default="demo_reference", nullable=False)

    __table_args__ = (
        CheckConstraint("home_team_id <> away_team_id", name="distinct_teams"),
    )


class TicketCategory(Base, TimestampMixin):
    __tablename__ = "ticket_categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), index=True, nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    demo_price_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)

    __table_args__ = (
        UniqueConstraint("match_id", "code", name="match_category_code"),
        CheckConstraint("code IN ('Standard', 'Premium', 'VIP')", name="valid_category_code"),
        CheckConstraint("demo_price_usd >= 0", name="non_negative_price"),
    )


class TicketInventory(Base, TimestampMixin):
    __tablename__ = "ticket_inventory"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), index=True, nullable=False)
    category_id: Mapped[int] = mapped_column(ForeignKey("ticket_categories.id"), nullable=False)
    total_allocatable: Mapped[int] = mapped_column(Integer, nullable=False)
    available_count: Mapped[int] = mapped_column(Integer, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    __table_args__ = (
        UniqueConstraint("match_id", "category_id", name="inventory_match_category"),
        CheckConstraint("total_allocatable >= 0", name="non_negative_total"),
        CheckConstraint("available_count >= 0", name="non_negative_available"),
        CheckConstraint("available_count <= total_allocatable", name="available_le_total"),
    )


class Reservation(Base, TimestampMixin):
    __tablename__ = "reservations"

    id: Mapped[int] = mapped_column(primary_key=True)
    purchaser_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending_payment", nullable=False)
    total_amount_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    inventory_restored: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_payment', 'confirmed', 'expired', 'cancelled', 'partially_refunded', 'refunded')",
            name="valid_reservation_status",
        ),
        CheckConstraint("total_amount_usd >= 0", name="non_negative_reservation_total"),
    )


class ReservationIdempotencyKey(Base, TimestampMixin):
    __tablename__ = "reservation_idempotency_keys"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    reservation_id: Mapped[int] = mapped_column(ForeignKey("reservations.id"), index=True, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "idempotency_key",
            name="uq_reservation_idempotency_user_key",
        ),
    )


class ReservationAttendee(Base, TimestampMixin):
    __tablename__ = "reservation_attendees"

    id: Mapped[int] = mapped_column(primary_key=True)
    reservation_id: Mapped[int] = mapped_column(ForeignKey("reservations.id"), index=True, nullable=False)
    category_id: Mapped[int] = mapped_column(ForeignKey("ticket_categories.id"), nullable=False)
    attendee_profile_id: Mapped[int] = mapped_column(
        ForeignKey("attendee_profiles.id"), index=True, nullable=False
    )
    unit_price_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="reserved", nullable=False)

    __table_args__ = (
        CheckConstraint(
            "status IN ('reserved', 'issued', 'returned', 'transferred', 'cancelled')",
            name="valid_res_attendee_status",
        ),
        CheckConstraint("unit_price_usd >= 0", name="non_negative_unit_price"),
    )


class IdentityMatchClaim(Base, TimestampMixin):
    __tablename__ = "identity_match_claims"

    id: Mapped[int] = mapped_column(primary_key=True)
    attendee_profile_id: Mapped[int] = mapped_column(
        ForeignKey("attendee_profiles.id"), nullable=False
    )
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), nullable=False)
    reservation_id: Mapped[int | None] = mapped_column(ForeignKey("reservations.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint("status IN ('active', 'released', 'consumed')", name="valid_claim_status"),
        Index(
            "uq_active_claim_per_attendee_match",
            "attendee_profile_id",
            "match_id",
            unique=True,
            postgresql_where="status = 'active'",
            sqlite_where=text("status = 'active'"),
        ),
    )


class Payment(Base, TimestampMixin):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    reservation_id: Mapped[int] = mapped_column(ForeignKey("reservations.id"), index=True, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    simulation_mode: Mapped[str] = mapped_column(String(32), default="simulated_only", nullable=False)
    amount_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="initiated", nullable=False)

    __table_args__ = (
        CheckConstraint("simulation_mode = 'simulated_only'", name="simulated_payment_only"),
        CheckConstraint(
            "status IN ('initiated', 'succeeded', 'failed', 'partially_refunded', 'refunded')",
            name="valid_payment_status",
        ),
        CheckConstraint("amount_usd >= 0", name="non_negative_payment_amount"),
    )


class Ticket(Base, TimestampMixin):
    __tablename__ = "tickets"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    reservation_attendee_id: Mapped[int] = mapped_column(
        ForeignKey("reservation_attendees.id"), nullable=False
    )
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), index=True, nullable=False)
    attendee_profile_id: Mapped[int] = mapped_column(
        ForeignKey("attendee_profiles.id"), index=True, nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), default="reserved", nullable=False)
    qr_nonce: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    qr_signature: Mapped[str] = mapped_column(String(256), nullable=False)
    qr_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('reserved', 'active', 'used', 'returned', 'transferred', 'voided')",
            name="valid_ticket_status",
        ),
        UniqueConstraint(
            "reservation_attendee_id",
            name="uq_tickets_reservation_attendee_id",
        ),
        Index(
            "uq_active_ticket_per_attendee_match",
            "match_id",
            "attendee_profile_id",
            unique=True,
            postgresql_where="status = 'active' AND qr_active = true",
        ),
    )


class TicketTransfer(Base, TimestampMixin):
    __tablename__ = "ticket_transfers"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"), index=True, nullable=False)
    from_attendee_id: Mapped[int] = mapped_column(ForeignKey("attendee_profiles.id"), nullable=False)
    to_attendee_id: Mapped[int] = mapped_column(ForeignKey("attendee_profiles.id"), nullable=False)
    previous_qr_nonce: Mapped[str] = mapped_column(String(128), nullable=False)
    new_qr_nonce: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="completed", nullable=False)

    __table_args__ = (
        CheckConstraint("from_attendee_id <> to_attendee_id", name="distinct_transfer_attendees"),
        CheckConstraint("status IN ('completed', 'rejected')", name="valid_transfer_status"),
    )


class Refund(Base, TimestampMixin):
    __tablename__ = "refunds"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"), index=True, nullable=False)
    payment_id: Mapped[int] = mapped_column(ForeignKey("payments.id"), index=True, nullable=False)
    requested_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), index=True, nullable=True
    )
    return_operation_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    policy_code: Mapped[str] = mapped_column(String(64), nullable=False)
    simulation_mode: Mapped[str] = mapped_column(
        String(32), default="simulated_only", nullable=False
    )
    currency: Mapped[str] = mapped_column(String(8), default="USD", nullable=False)
    original_amount_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    refund_amount_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(512), nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    status: Mapped[str] = mapped_column(String(32), default="processed", nullable=False)

    __table_args__ = (
        UniqueConstraint("ticket_id", name="uq_refunds_ticket_id"),
        CheckConstraint("refund_amount_usd > 0", name="positive_refund_amount"),
        CheckConstraint(
            "original_amount_usd IS NULL OR (original_amount_usd > 0 AND refund_amount_usd <= original_amount_usd)",
            name="valid_refund_amount_bounds",
        ),
        CheckConstraint(
            "simulation_mode = 'simulated_only'",
            name="simulated_refund_only",
        ),
        CheckConstraint(
            "status IN ('approved', 'processed', 'rejected')",
            name="valid_refund_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"), index=True, nullable=False)
    payment_id: Mapped[int] = mapped_column(ForeignKey("payments.id"), index=True, nullable=False)
    return_operation_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    policy_code: Mapped[str] = mapped_column(String(64), nullable=False)
    refund_amount_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="processed", nullable=False)

    __table_args__ = (
        CheckConstraint("refund_amount_usd > 0", name="positive_refund_amount"),
        CheckConstraint("status IN ('approved', 'processed', 'rejected')", name="valid_refund_status"),
    )


class QRValidation(Base):
    __tablename__ = "qr_validations"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"), index=True, nullable=False)
    gate_code: Mapped[str] = mapped_column(String(64), nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    scanned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "outcome IN ('admitted', 'duplicate_entry', 'invalid_or_inactive_qr', 'wrong_match')",
            name="valid_qr_outcome",
        ),
        Index(
            "uq_single_admission_per_ticket",
            "ticket_id",
            unique=True,
            postgresql_where="outcome = 'admitted'",
        ),
    )


class FraudAssessment(Base, TimestampMixin):
    __tablename__ = "fraud_assessments"

    id: Mapped[int] = mapped_column(primary_key=True)
    reservation_id: Mapped[int | None] = mapped_column(ForeignKey("reservations.id"), nullable=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    model_version: Mapped[str] = mapped_column(String(128), nullable=False)
    data_origin: Mapped[str] = mapped_column(String(32), default="synthetic_demo", nullable=False)
    suspicious_probability: Mapped[Decimal] = mapped_column(Numeric(8, 6), nullable=False)
    risk_category: Mapped[str] = mapped_column(String(16), nullable=False)
    review_status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    reviewed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    __table_args__ = (
        CheckConstraint("data_origin = 'synthetic_demo'", name="fraud_synthetic_demo_origin"),
        CheckConstraint("suspicious_probability >= 0 AND suspicious_probability <= 1", name="prob_0_to_1"),
        CheckConstraint("risk_category IN ('Low', 'Medium', 'High')", name="valid_risk_category"),
        CheckConstraint(
            "review_status IN ('pending', 'confirmed_suspicious', 'not_suspicious')",
            name="valid_review_status",
        ),
    )


class DemandForecast(Base, TimestampMixin):
    __tablename__ = "demand_forecasts"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int | None] = mapped_column(ForeignKey("matches.id"), nullable=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("ticket_categories.id"), nullable=True)
    model_version: Mapped[str] = mapped_column(String(128), nullable=False)
    data_origin: Mapped[str] = mapped_column(String(32), default="simulated_demo", nullable=False)
    predicted_potential_demand: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    reported_stadium_capacity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    capacity_pressure_ratio: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    estimated_unmet_demand: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)

    __table_args__ = (
        CheckConstraint("data_origin = 'simulated_demo'", name="demand_simulated_demo_origin"),
        CheckConstraint("predicted_potential_demand >= 0", name="non_negative_potential_demand"),
        CheckConstraint("reported_stadium_capacity >= 0", name="non_negative_forecast_capacity"),
    )


class AIConversation(Base, TimestampMixin):
    __tablename__ = "ai_conversations"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True, nullable=True)
    scope: Mapped[str] = mapped_column(String(16), nullable=False)
    prompt_text: Mapped[str] = mapped_column(Text, nullable=False)
    response_text: Mapped[str] = mapped_column(Text, nullable=False)
    tools_invoked_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)

    __table_args__ = (
        CheckConstraint("scope IN ('fan', 'admin')", name="valid_ai_scope"),
    )


class AuditLog(Base, TimestampMixin):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True, nullable=True)
    entity_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    details_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)