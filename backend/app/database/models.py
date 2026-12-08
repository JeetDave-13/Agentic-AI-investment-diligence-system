import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    DateTime,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class AnalysisRun(Base):
    """One uploaded pitch deck and its analysis run."""

    __tablename__ = "analyses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    # Single-analyst MVP. Kept so multi-user support can be added later.
    user_id: Mapped[str] = mapped_column(String(36), default="local", index=True)
    company_name: Mapped[str] = mapped_column(String(200))
    context: Mapped[str | None] = mapped_column(Text, nullable=True)
    filename: Mapped[str] = mapped_column(String(300))
    stored_path: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), default="queued")
    claim_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    documents: Mapped[list["PitchDocument"]] = relationship(
        back_populates="analysis",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class PitchDocument(Base):
    """A pitch deck uploaded as part of an analysis run."""

    __tablename__ = "pitch_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    filename: Mapped[str] = mapped_column(String(300))
    file_path: Mapped[str] = mapped_column(String(500))
    analysis_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("analyses.id", ondelete="CASCADE"),
        index=True,
    )
    analysis: Mapped["AnalysisRun"] = relationship(back_populates="documents")


class ClaimRecord(Base):
    """A validated claim extracted during an analysis."""

    __tablename__ = "analysis_claims"
    __table_args__ = (
        UniqueConstraint("analysis_id", "claim_id", name="uq_analysis_claim_id"),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    analysis_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("analyses.id", ondelete="CASCADE"),
        index=True,
    )
    claim_id: Mapped[str] = mapped_column(String(100))
    claim_text: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(40))
    slide_number: Mapped[int] = mapped_column(Integer)
    exact_quote: Mapped[str] = mapped_column(Text)
    context: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    confidence: Mapped[float | None] = mapped_column(nullable=True)
    verification_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class AnalysisEvent(Base):
    """A persisted progress event for one analysis run."""

    __tablename__ = "analysis_events"
    __table_args__ = (
        UniqueConstraint("analysis_id", "sequence", name="uq_analysis_event_sequence"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("analyses.id", ondelete="CASCADE"),
        index=True,
    )
    event: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20))
    message: Mapped[str] = mapped_column(Text)
    sequence: Mapped[int] = mapped_column(Integer)
    agent: Mapped[str | None] = mapped_column(String(32), nullable=True)
    claim_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ResearchTaskRecord(Base):
    """One idempotent research task for a stored claim."""

    __tablename__ = "research_tasks"
    __table_args__ = (
        UniqueConstraint("analysis_id", "dedupe_key", name="uq_research_task_dedupe"),
        ForeignKeyConstraint(
            ["analysis_id", "claim_id"],
            ["analysis_claims.analysis_id", "analysis_claims.claim_id"],
            ondelete="CASCADE",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    analysis_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("analyses.id", ondelete="CASCADE"),
        index=True,
    )
    claim_id: Mapped[str] = mapped_column(String(100))
    agent: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(32), default="queued")
    entity: Mapped[str] = mapped_column(String(300))
    metric: Mapped[str | None] = mapped_column(String(200), nullable=True)
    value: Mapped[str | None] = mapped_column(String(200), nullable=True)
    time_period: Mapped[str | None] = mapped_column(String(200), nullable=True)
    claim_type: Mapped[str] = mapped_column(String(32), default="factual")
    dedupe_key: Mapped[str] = mapped_column(String(64))
    query_count: Mapped[int] = mapped_column(Integer, default=0)
    fetch_count: Mapped[int] = mapped_column(Integer, default=0)
    model_call_count: Mapped[int] = mapped_column(Integer, default=0)
    discarded_findings: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ResearchSourceRecord(Base):
    """A distinct retrieved source and its content snapshot."""

    __tablename__ = "sources"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    normalized_url: Mapped[str] = mapped_column(String(2048), unique=True)
    url: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    source_type: Mapped[str] = mapped_column(String(32))
    publication_date: Mapped[str | None] = mapped_column(String(80), nullable=True)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    content_hash: Mapped[str] = mapped_column(String(64))
    credibility: Mapped[str] = mapped_column(String(16))
    credibility_reason: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)


class ResearchFindingRecord(Base):
    """Grounded evidence associated with one claim and one research task."""

    __tablename__ = "research_findings"
    __table_args__ = (
        ForeignKeyConstraint(
            ["analysis_id", "claim_id"],
            ["analysis_claims.analysis_id", "analysis_claims.claim_id"],
            ondelete="CASCADE",
        ),
    )

    finding_id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    analysis_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("analyses.id", ondelete="CASCADE"),
        index=True,
    )
    claim_id: Mapped[str] = mapped_column(String(100))
    task_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("research_tasks.id", ondelete="CASCADE"),
        index=True,
    )
    source_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("sources.id"),
        index=True,
    )
    agent_name: Mapped[str] = mapped_column(String(80))
    finding_summary: Mapped[str] = mapped_column(Text)
    evidence_text: Mapped[str] = mapped_column(Text)
    stance: Mapped[str] = mapped_column(String(16))
    stance_rationale: Mapped[str] = mapped_column(Text)
    source_title: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(Text)
    source_type: Mapped[str] = mapped_column(String(32))
    publication_date: Mapped[str | None] = mapped_column(String(80), nullable=True)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    relevance: Mapped[float] = mapped_column()
    credibility: Mapped[str] = mapped_column(String(16))
    credibility_reason: Mapped[str] = mapped_column(Text)
    research_status: Mapped[str] = mapped_column(String(32))
    limitations: Mapped[str | None] = mapped_column(Text, nullable=True)


class VerificationResultRecord(Base):
    """Auditable system verification output for one stored claim."""

    __tablename__ = "verification_results"
    __table_args__ = (
        UniqueConstraint(
            "analysis_id",
            "claim_id",
            name="uq_verification_result_analysis_claim",
        ),
        ForeignKeyConstraint(
            ["analysis_id", "claim_id"],
            ["analysis_claims.analysis_id", "analysis_claims.claim_id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "status IN ('supported', 'contradicted', 'unverifiable', 'needs_review')",
            name="ck_verification_result_status",
        ),
        CheckConstraint(
            "confidence >= 0 AND confidence <= 1",
            name="ck_verification_result_confidence",
        ),
        CheckConstraint(
            "verdict_source IN ('system', 'analyst')",
            name="ck_verification_result_verdict_source",
        ),
        Index(
            "ix_verification_results_analysis_status",
            "analysis_id",
            "status",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    analysis_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("analyses.id", ondelete="CASCADE"),
        index=True,
    )
    claim_id: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(24))
    confidence: Mapped[float] = mapped_column()
    rationale: Mapped[str] = mapped_column(Text)
    evidence_ids: Mapped[list[str]] = mapped_column(JSON)
    limitations: Mapped[list[str]] = mapped_column(JSON)
    verdict_source: Mapped[str] = mapped_column(String(16), default="system")
    needs_human_review_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    check_trace: Mapped[dict] = mapped_column(JSON)
    verifier_output: Mapped[dict] = mapped_column(JSON)
    critic_output: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ConsistencyRunRecord(Base):
    """Latest consistency and red-flag analysis run for one analysis."""

    __tablename__ = "consistency_runs"
    __table_args__ = (
        UniqueConstraint("analysis_id", name="uq_consistency_run_analysis"),
        CheckConstraint(
            "status IN ('running', 'completed', 'partial', 'failed', 'skipped', 'interrupted')",
            name="ck_consistency_run_status",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    analysis_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("analyses.id", ondelete="CASCADE"),
        index=True,
    )
    status: Mapped[str] = mapped_column(String(20), default="running")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class ConsistencyFindingRecord(Base):
    """Grounded consistency finding or uncertainty/coverage warning."""

    __tablename__ = "consistency_findings"
    __table_args__ = (
        UniqueConstraint(
            "run_id",
            "finding_id",
            name="uq_consistency_finding_run_id",
        ),
        ForeignKeyConstraint(
            ["analysis_id", "claim_id"],
            ["analysis_claims.analysis_id", "analysis_claims.claim_id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "kind IN ('inconsistency', 'coverage_warning')",
            name="ck_consistency_finding_kind",
        ),
        CheckConstraint(
            "category IN ('financial_inconsistency', 'traction_inconsistency', "
            "'market_size_inconsistency', 'conflicting_evidence', "
            "'unsupported_material_claim', 'timeline_inconsistency', "
            "'research_coverage_limitation')",
            name="ck_consistency_finding_category",
        ),
        CheckConstraint(
            "severity IN ('low', 'medium', 'high', 'critical')",
            name="ck_consistency_finding_severity",
        ),
        CheckConstraint(
            "confidence >= 0 AND confidence <= 1",
            name="ck_consistency_finding_confidence",
        ),
    )

    finding_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    rule_id: Mapped[str] = mapped_column(
        String(80),
        nullable=False,
        default="legacy_consistency",
        server_default=text("'legacy_consistency'"),
    )
    is_red_flag: Mapped[bool] = mapped_column(
        nullable=False,
        default=False,
        server_default=text("0"),
    )
    run_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("consistency_runs.id", ondelete="CASCADE"),
        index=True,
    )
    analysis_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("analyses.id", ondelete="CASCADE"),
        index=True,
    )
    claim_id: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(24))
    assessment_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="possible_inconsistency",
        server_default=text("'possible_inconsistency'"),
    )
    category: Mapped[str] = mapped_column(String(40))
    severity: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(240))
    description: Mapped[str] = mapped_column(Text)
    related_claim_ids: Mapped[list[str]] = mapped_column(JSON)
    related_verification_result_ids: Mapped[list[str]] = mapped_column(JSON)
    supporting_finding_ids: Mapped[list[str]] = mapped_column(JSON)
    evidence_ids: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
        server_default=text("'[]'"),
    )
    slide_numbers: Mapped[list[int]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
        server_default=text("'[]'"),
    )
    quoted_text: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
        server_default=text("'[]'"),
    )
    evidence_references: Mapped[list[dict]] = mapped_column(JSON)
    why_it_matters: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column()
    recommended_human_review_action: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_now,
        onupdate=_now,
    )


# Existing API and tests can use this shorter name; it is the same SQLAlchemy model.
Analysis = AnalysisRun
