"""Public and admin schemas for the research measurement layer.

The API only ever exchanges the pseudonymous ``research_id``. Direct
identifiers may enter through the consent endpoint (encrypted at rest) but are
never returned by any endpoint.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

ConsentAction = Literal["opt_in", "opt_out", "withdraw", "retention_update"]
ConsentStatus = Literal["not_consented", "opted_in", "opted_out", "withdrawn"]
AssessmentKind = Literal["pre", "post", "delayed", "transfer"]
AssessmentStatus = Literal["scheduled", "in_progress", "completed", "abandoned"]
FindingStatus = Literal["draft", "review", "published", "retired"]
MetricKind = Literal["north_star", "module", "guardrail"]


class ConsentIn(BaseModel):
    action: ConsentAction
    anonymous_id: UUID | None = None
    data_uses: list[str] = Field(default_factory=list, max_length=20)
    retention_days: int = Field(default=365, ge=30, le=3650)
    policy_version: str | None = Field(default=None, max_length=40)
    client_event_id: str = Field(min_length=8, max_length=80)
    contact_email: str | None = Field(default=None, max_length=320)
    source: Literal["consent_center", "api", "import"] = "consent_center"


class ConsentOut(BaseModel):
    research_id: str | None
    status: ConsentStatus
    data_uses: list[str]
    retention_days: int | None
    policy_version: str
    effective_at: datetime | None
    expires_at: datetime | None
    learning_unaffected: bool = True


class FlagOut(BaseModel):
    key: str
    enabled: bool
    variant: str
    source: Literal["experiment", "flag", "default"]
    experiment_key: str | None = None
    rollout: int = 0


class FlagsOut(BaseModel):
    research_id: str | None
    flags: dict[str, FlagOut]


class ExposureIn(BaseModel):
    flag_key: str = Field(min_length=2, max_length=80)
    anonymous_id: UUID | None = None
    surface: str = Field(default="unknown", max_length=120)
    client_event_id: str = Field(min_length=8, max_length=80)
    metadata: dict = Field(default_factory=dict)


class ExposureOut(BaseModel):
    recorded: bool
    reason: str
    research_id: str | None = None
    experiment_key: str | None = None
    variant: str | None = None


class MetricOut(BaseModel):
    key: str
    name: str
    description: str
    module: str
    kind: MetricKind
    formula: str
    numerator: str
    denominator: str
    window: str
    missing_policy: str
    unit: str
    direction: Literal["higher_better", "lower_better"]
    version: str
    owner: str
    status: Literal["draft", "active", "retired"]
    sql: str | None = None


class SnapshotIn(BaseModel):
    metric_key: str = Field(min_length=3, max_length=120)
    period: Literal["daily", "weekly"] = "daily"
    period_start: date
    module: str | None = Field(default=None, max_length=40)
    dimension_key: str = Field(default="all", max_length=80)
    value: float | None = None
    numerator: float | None = None
    denominator: float | None = None
    sample_size: int = Field(default=0, ge=0)
    ci_low: float | None = None
    ci_high: float | None = None
    ci_method: str | None = Field(default=None, max_length=40)
    status: Literal["ok", "insufficient_data"] = "ok"
    dimensions: dict = Field(default_factory=dict)


class SnapshotOut(SnapshotIn):
    id: UUID
    module: str
    computed_at: datetime


class ComputeIn(BaseModel):
    period: Literal["daily", "weekly"] = "daily"
    period_start: date
    metric_keys: list[str] = Field(default_factory=list, max_length=50)


class AssessmentIn(BaseModel):
    research_id: str | None = Field(default=None, max_length=40)
    anonymous_id: UUID | None = None
    module: str = Field(min_length=2, max_length=40)
    kind: AssessmentKind
    instrument: str = Field(min_length=2, max_length=120)
    instrument_version: str = Field(min_length=1, max_length=40)
    client_assessment_id: str = Field(min_length=8, max_length=80)
    scheduled_for: datetime | None = None
    metadata: dict = Field(default_factory=dict)


class AssessmentPatch(BaseModel):
    status: AssessmentStatus | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    score: float | None = None
    max_score: float | None = Field(default=None, gt=0)
    responses: dict | None = None


class AssessmentOut(BaseModel):
    id: UUID
    research_id: str
    module: str
    kind: AssessmentKind
    instrument: str
    instrument_version: str
    status: AssessmentStatus
    client_assessment_id: str
    scheduled_for: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    score: float | None
    max_score: float | None
    responses: dict
    metadata: dict
    created_at: datetime
    updated_at: datetime


class OutcomeIn(BaseModel):
    research_id: str | None = Field(default=None, max_length=40)
    anonymous_id: UUID | None = None
    assessment_id: UUID | None = None
    module: str = Field(min_length=2, max_length=40)
    metric_key: str = Field(min_length=3, max_length=120)
    value: float
    unit: str = Field(min_length=1, max_length=40)
    window_start: datetime | None = None
    window_end: datetime | None = None
    observed_at: datetime | None = None
    source: str = Field(default="manual", max_length=60)
    metadata: dict = Field(default_factory=dict)


class OutcomeOut(BaseModel):
    id: UUID
    research_id: str
    assessment_id: UUID | None
    module: str
    metric_key: str
    value: float
    unit: str
    window_start: datetime | None
    window_end: datetime | None
    observed_at: datetime
    source: str
    metadata: dict
    created_at: datetime


class QualityCheckOut(BaseModel):
    check_key: str
    check_date: date
    module: str
    severity: Literal["info", "warn", "block"]
    status: Literal["pass", "warn", "fail"]
    observed: float | None
    expected: float | None
    details: dict
    run_at: datetime


class QualityReportOut(BaseModel):
    days: int
    checks: list[QualityCheckOut]
    event_volume: list[dict]
    summary: dict


class FindingIn(BaseModel):
    finding_key: str = Field(min_length=3, max_length=120)
    title: str = Field(min_length=3, max_length=240)
    conclusion: str = Field(min_length=3, max_length=4000)
    effect_size: float | None = None
    effect_metric: str | None = Field(default=None, max_length=120)
    sample_size: int = Field(default=0, ge=0)
    ci_low: float | None = None
    ci_high: float | None = None
    boundaries: str = Field(default="", max_length=4000)
    citations: list[dict] = Field(default_factory=list, max_length=50)
    experiment_key: str | None = Field(default=None, max_length=120)
    status: FindingStatus = "draft"
    owner: str = Field(default="research", max_length=80)


class FindingPatch(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=240)
    conclusion: str | None = Field(default=None, min_length=3, max_length=4000)
    effect_size: float | None = None
    sample_size: int | None = Field(default=None, ge=0)
    ci_low: float | None = None
    ci_high: float | None = None
    boundaries: str | None = Field(default=None, max_length=4000)
    citations: list[dict] | None = Field(default=None, max_length=50)
    status: FindingStatus | None = None


class FindingOut(BaseModel):
    id: UUID
    finding_key: str
    title: str
    conclusion: str
    effect_size: float | None
    effect_metric: str | None
    sample_size: int
    ci_low: float | None
    ci_high: float | None
    boundaries: str
    citations: list
    experiment_key: str | None
    status: FindingStatus
    owner: str
    created_at: datetime
    updated_at: datetime


class FlagUpdate(BaseModel):
    enabled: bool | None = None
    rollout: int | None = Field(default=None, ge=0, le=100)
    default_variant: str | None = Field(default=None, max_length=80)
    experiment_key: str | None = Field(default=None, max_length=120)
    updated_by: str = Field(default="admin", max_length=80)


class FlagAdminOut(FlagOut):
    description: str
    default_variant: str
    updated_by: str
    updated_at: datetime


class VariantOut(BaseModel):
    key: str
    name: str
    weight: int
    payload: dict


class ExperimentOut(BaseModel):
    key: str
    name: str
    description: str
    module: str
    status: Literal["draft", "running", "paused", "stopped", "completed"]
    hypothesis: str
    primary_metric: str | None
    guardrail_metrics: list
    salt: str
    traffic_fraction: float
    stop_reason: str | None
    variants: list[VariantOut]
    exposure_counts: dict[str, int]
    assignment_count: int
    start_at: datetime | None
    end_at: datetime | None


class ExperimentUpdate(BaseModel):
    status: Literal["draft", "running", "paused", "stopped", "completed"] | None = None
    stop_reason: str | None = Field(default=None, max_length=500)
    traffic_fraction: float | None = Field(default=None, ge=0, le=1)


class OverviewOut(BaseModel):
    days: int
    generated_at: datetime
    event_volume: list[dict]
    module_usage: list[dict]
    quality: dict
    consent: dict
    exposures: list[dict]
    metrics: list[dict]
    experiments: list[dict]
    exports: list[dict]
    findings: dict
