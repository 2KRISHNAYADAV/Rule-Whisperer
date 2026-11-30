from datetime import datetime, timezone
import uuid
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


class Policy(Base):
    __tablename__ = "policies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    domain: Mapped[str] = mapped_column(String(64), default="loan_approval", nullable=False)

    draft_instruction: Mapped[str] = mapped_column(Text, default="", nullable=False)
    draft_rules: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    draft_validation: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    is_draft_validated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    fallback_action: Mapped[str] = mapped_column(String(32), default="NO_MATCH", nullable=False)
    published_version: Mapped[int | None] = mapped_column(Integer, nullable=True)

    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    updated_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    versions: Mapped[list["PolicyVersion"]] = relationship(
        "PolicyVersion", back_populates="policy", cascade="all, delete-orphan", order_by="PolicyVersion.version_number.desc()"
    )
    audit_logs: Mapped[list["PolicyAuditLog"]] = relationship(
        "PolicyAuditLog", back_populates="policy", cascade="all, delete-orphan", order_by="PolicyAuditLog.created_at.desc()"
    )


class PolicyVersion(Base):
    """Immutable snapshot of a published policy version."""

    __tablename__ = "policy_versions"
    __table_args__ = (
        UniqueConstraint("policy_id", "version_number", name="uq_policy_version_number"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    policy_id: Mapped[str] = mapped_column(String(36), ForeignKey("policies.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="published", nullable=False)

    source_instruction: Mapped[str] = mapped_column(Text, default="", nullable=False)
    rules: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    validation_report: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    fallback_action: Mapped[str] = mapped_column(String(32), default="NO_MATCH", nullable=False)
    change_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)

    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    policy: Mapped["Policy"] = relationship("Policy", back_populates="versions")


class PolicyAuditLog(Base):
    __tablename__ = "policy_audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    policy_id: Mapped[str] = mapped_column(String(36), ForeignKey("policies.id", ondelete="CASCADE"), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    actor: Mapped[str] = mapped_column(String(120), nullable=False)
    details: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    policy: Mapped["Policy"] = relationship("Policy", back_populates="audit_logs")


class DecisionRecord(Base):
    """Immutable audit record of a deterministic rule execution."""

    __tablename__ = "decision_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    policy_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("policies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    policy_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    applicant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    sanitized_input: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    executed_rule_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    matched_rule_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    winning_rule_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    final_outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    manual_review_required: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    rules_manually_approved: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    evidence_references: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    executed_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
