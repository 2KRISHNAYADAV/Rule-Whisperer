from datetime import datetime, timezone
import secrets
from typing import Any, Optional
from sqlalchemy import Boolean, DateTime, Float, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base


class CollateralVerificationRecord(Base):
    """Server-side record of independently verified collateral (Paragraph 27 assay/valuation & Paragraph 13 ownership)."""

    __tablename__ = "collateral_verifications"

    id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: f"CV-{secrets.token_hex(16)}"
    )
    applicant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    collateral_type: Mapped[str] = mapped_column(String(64), nullable=False)
    appraised_value: Mapped[float] = mapped_column(Float, nullable=False)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False, default="unverified")
    verification_source: Mapped[str] = mapped_column(String(120), nullable=False)
    verified_by: Mapped[str] = mapped_column(String(120), nullable=False)
    verified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    ownership_declared: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ownership_verification_status: Mapped[str] = mapped_column(String(32), nullable=False, default="unverified")
    ownership_verified_by: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    assay_certificate_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class CollateralVerificationAudit(Base):
    """Audit trail for collateral verification attempts, changes, and rejected/unauthorized actions."""

    __tablename__ = "collateral_verification_audits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    verification_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    actor: Mapped[str] = mapped_column(String(120), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
