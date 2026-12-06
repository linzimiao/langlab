"""HTTP surface of the research measurement layer.

Participant endpoints are anonymous-first and only exchange a pseudonymous
``research_id``. Admin endpoints require a signed-in user with ``role=admin``;
none of them return direct identifiers.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..auth import AuthContext
from ..db import get_conn
from ..domains.common import capability, enforce_csrf_if_authenticated, optional_auth
from . import quality, service
from .schemas import (
    AssessmentIn,
    AssessmentOut,
    AssessmentPatch,
    ComputeIn,
    ConsentIn,
    ConsentOut,
    ExperimentOut,
    ExperimentUpdate,
    ExposureIn,
    ExposureOut,
    FindingIn,
    FindingOut,
    FindingPatch,
    FlagAdminOut,
    FlagsOut,
    FlagUpdate,
    MetricOut,
    OutcomeIn,
    OutcomeOut,
    OverviewOut,
    QualityReportOut,
    SnapshotIn,
    SnapshotOut,
)

router = APIRouter(tags=["research"])

CAPABILITIES = capability(
    "research",
    status="mvp",
    maturity="measurement-foundation",
    tables=[
        "research.metric_definitions",
        "research.metric_snapshots",
        "research.experiments",
        "research.variants",
        "research.assignments",
        "research.exposures",
        "research.feature_flags",
        "research.assessments",
        "research.outcomes",
        "research.consents",
        "research.subjects",
        "research.pii_vault",
        "research.data_quality_checks",
        "research.data_exports",
        "research.findings",
    ],
    endpoints=[
        "GET /api/v1/research/metrics",
        "GET /api/v1/research/consent",
        "POST /api/v1/research/consent",
        "GET /api/v1/research/flags",
        "POST /api/v1/research/exposures",
        "GET /api/v1/research/assessments",
        "POST /api/v1/research/assessments",
        "PATCH /api/v1/research/assessments/{assessment_id}",
        "GET /api/v1/research/outcomes",
        "POST /api/v1/research/outcomes",
        "GET /api/v1/research/admin/overview",
        "GET /api/v1/research/admin/quality",
        "POST /api/v1/research/admin/quality/run",
        "GET /api/v1/research/admin/flags",
        "PATCH /api/v1/research/admin/flags/{key}",
        "GET /api/v1/research/admin/experiments",
        "PATCH /api/v1/research/admin/experiments/{key}",
        "GET /api/v1/research/admin/findings",
        "POST /api/v1/research/admin/findings",
        "PATCH /api/v1/research/admin/findings/{finding_key}",
        "GET /api/v1/research/admin/snapshots",
        "POST /api/v1/research/admin/snapshots/compute",
        "GET /api/v1/research/admin/exports",
    ],
    features=[
        "pseudonymous research_id with an encrypted, separated PII vault",
        "append-only consent actions with withdrawal and retention metadata",
        "deterministic SHA-256 bucket assignment, idempotent exposure recording",
        "feature flag service already driving the speaking reverse experiment",
        "event schema v2 with client timestamps and daily quality checks",
        "metric dictionary, snapshots, assessment/outcome APIs and evidence cards",
        "masked Parquet export plus DuckDB views for local analysis",
    ],
    next_steps=[
        "causal analysis and pre-registered experiment readouts (R1)",
        "scheduled quality jobs and consent-expiry purge automation",
        "full assessment UI and reviewer workflow for evidence cards",
    ],
)


def _require_admin(request: Request, conn: Connection) -> AuthContext:
    auth = optional_auth(request, conn)
    if auth is None:
        raise HTTPException(status_code=401, detail="authentication required")
    role = conn.execute(
        text("SELECT role FROM users WHERE id = :uid AND deleted_at IS NULL"),
        {"uid": auth.user_id},
    ).scalar_one_or_none()
    if role != "admin":
        raise HTTPException(status_code=403, detail="admin role required")
    return auth


def _admin_write(request: Request, auth: AuthContext) -> None:
    enforce_csrf_if_authenticated(request, auth)


@router.get("/api/v1/research/capabilities")
def research_capabilities() -> dict:
    return CAPABILITIES


# ---------------------------------------------------------------------------
# Participant endpoints
# ---------------------------------------------------------------------------


@router.get("/api/v1/research/metrics", response_model=list[MetricOut])
def list_metrics(conn: Connection = Depends(get_conn)) -> list[MetricOut]:
    return service.list_metrics(conn)


@router.get("/api/v1/research/consent", response_model=ConsentOut)
def get_consent(
    request: Request,
    anonymous_id: UUID | None = Query(default=None),
    research_id: str | None = Query(default=None, max_length=40),
    conn: Connection = Depends(get_conn),
) -> ConsentOut:
    auth = optional_auth(request, conn)
    return service.get_consent(conn, auth, anonymous_id, research_id)


@router.post("/api/v1/research/consent", response_model=ConsentOut)
def record_consent(
    payload: ConsentIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> ConsentOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.record_consent(conn, payload, auth)


@router.get("/api/v1/research/flags", response_model=FlagsOut)
def get_flags(
    request: Request,
    anonymous_id: UUID | None = Query(default=None),
    conn: Connection = Depends(get_conn),
) -> FlagsOut:
    auth = optional_auth(request, conn)
    research_id, flags = service.get_flags(conn, auth, anonymous_id)
    return FlagsOut(research_id=research_id, flags=flags)


@router.post("/api/v1/research/exposures", response_model=ExposureOut, status_code=201)
def record_exposure(
    payload: ExposureIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> ExposureOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.record_exposure(conn, payload, auth)


@router.post("/api/v1/research/assessments", response_model=AssessmentOut, status_code=201)
def create_assessment(
    payload: AssessmentIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> AssessmentOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.create_assessment(conn, payload, auth)


@router.get("/api/v1/research/assessments", response_model=list[AssessmentOut])
def list_assessments(
    request: Request,
    anonymous_id: UUID | None = Query(default=None),
    research_id: str | None = Query(default=None, max_length=40),
    limit: int = Query(default=50, ge=1, le=200),
    conn: Connection = Depends(get_conn),
) -> list[AssessmentOut]:
    auth = optional_auth(request, conn)
    return service.list_assessments(conn, auth, anonymous_id, research_id, limit)


@router.patch(
    "/api/v1/research/assessments/{assessment_id}",
    response_model=AssessmentOut,
)
def update_assessment(
    assessment_id: UUID,
    payload: AssessmentPatch,
    request: Request,
    anonymous_id: UUID | None = Query(default=None),
    research_id: str | None = Query(default=None, max_length=40),
    conn: Connection = Depends(get_conn),
) -> AssessmentOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.update_assessment(
        conn, assessment_id, payload, auth, anonymous_id, research_id
    )


@router.post("/api/v1/research/outcomes", response_model=OutcomeOut, status_code=201)
def create_outcome(
    payload: OutcomeIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> OutcomeOut:
    auth = optional_auth(request, conn)
    enforce_csrf_if_authenticated(request, auth)
    return service.create_outcome(conn, payload, auth)


@router.get("/api/v1/research/outcomes", response_model=list[OutcomeOut])
def list_outcomes(
    request: Request,
    anonymous_id: UUID | None = Query(default=None),
    research_id: str | None = Query(default=None, max_length=40),
    limit: int = Query(default=50, ge=1, le=200),
    conn: Connection = Depends(get_conn),
) -> list[OutcomeOut]:
    auth = optional_auth(request, conn)
    return service.list_outcomes(conn, auth, anonymous_id, research_id, limit)


# ---------------------------------------------------------------------------
# Admin endpoints
# ---------------------------------------------------------------------------


@router.get("/api/v1/research/admin/overview", response_model=OverviewOut)
def admin_overview(
    request: Request,
    days: int = Query(default=7, ge=1, le=90),
    conn: Connection = Depends(get_conn),
) -> OverviewOut:
    _require_admin(request, conn)
    return OverviewOut(**service.overview(conn, days))


@router.get("/api/v1/research/admin/quality", response_model=QualityReportOut)
def admin_quality(
    request: Request,
    days: int = Query(default=7, ge=1, le=90),
    conn: Connection = Depends(get_conn),
) -> QualityReportOut:
    _require_admin(request, conn)
    return QualityReportOut(**quality.report(conn, days))


@router.post("/api/v1/research/admin/quality/run", response_model=QualityReportOut)
def run_quality(
    request: Request,
    day: date | None = Body(default=None, embed=True),
    conn: Connection = Depends(get_conn),
) -> QualityReportOut:
    auth = _require_admin(request, conn)
    _admin_write(request, auth)
    quality.run_checks(conn, day or date.today())
    return QualityReportOut(**quality.report(conn, 1))


@router.get("/api/v1/research/admin/flags", response_model=list[FlagAdminOut])
def admin_flags(
    request: Request,
    conn: Connection = Depends(get_conn),
) -> list[FlagAdminOut]:
    _require_admin(request, conn)
    return service.list_admin_flags(conn)


@router.patch("/api/v1/research/admin/flags/{key}", response_model=FlagAdminOut)
def admin_update_flag(
    key: str,
    payload: FlagUpdate,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> FlagAdminOut:
    auth = _require_admin(request, conn)
    _admin_write(request, auth)
    return service.update_flag(conn, key, payload)


@router.get("/api/v1/research/admin/experiments", response_model=list[ExperimentOut])
def admin_experiments(
    request: Request,
    conn: Connection = Depends(get_conn),
) -> list[ExperimentOut]:
    _require_admin(request, conn)
    return service.list_experiments(conn)


@router.patch(
    "/api/v1/research/admin/experiments/{key}",
    response_model=ExperimentOut,
)
def admin_update_experiment(
    key: str,
    payload: ExperimentUpdate,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> ExperimentOut:
    auth = _require_admin(request, conn)
    _admin_write(request, auth)
    return service.update_experiment(conn, key, payload)


@router.get("/api/v1/research/admin/findings", response_model=list[FindingOut])
def admin_findings(
    request: Request,
    status: str | None = Query(default=None),
    conn: Connection = Depends(get_conn),
) -> list[FindingOut]:
    _require_admin(request, conn)
    return service.list_findings(conn, status)


@router.post(
    "/api/v1/research/admin/findings",
    response_model=FindingOut,
    status_code=201,
)
def admin_create_finding(
    payload: FindingIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> FindingOut:
    auth = _require_admin(request, conn)
    _admin_write(request, auth)
    return service.create_finding(conn, payload)


@router.patch(
    "/api/v1/research/admin/findings/{finding_key}",
    response_model=FindingOut,
)
def admin_update_finding(
    finding_key: str,
    payload: FindingPatch,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> FindingOut:
    auth = _require_admin(request, conn)
    _admin_write(request, auth)
    return service.update_finding(conn, finding_key, payload)


@router.get(
    "/api/v1/research/admin/snapshots",
    response_model=list[SnapshotOut],
)
def admin_snapshots(
    request: Request,
    metric_key: str | None = Query(default=None),
    period: str | None = Query(default=None, pattern="^(daily|weekly)$"),
    limit: int = Query(default=100, ge=1, le=500),
    conn: Connection = Depends(get_conn),
) -> list[SnapshotOut]:
    _require_admin(request, conn)
    return service.list_snapshots(conn, metric_key, period, limit)


@router.post(
    "/api/v1/research/admin/snapshots",
    response_model=SnapshotOut,
    status_code=201,
)
def admin_create_snapshot(
    payload: SnapshotIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> SnapshotOut:
    auth = _require_admin(request, conn)
    _admin_write(request, auth)
    return service.create_snapshot(conn, payload)


@router.post(
    "/api/v1/research/admin/snapshots/compute",
    response_model=list[dict],
)
def admin_compute_snapshots(
    payload: ComputeIn,
    request: Request,
    conn: Connection = Depends(get_conn),
) -> list[dict]:
    auth = _require_admin(request, conn)
    _admin_write(request, auth)
    return service.compute_snapshots(conn, payload.period, payload.period_start, payload.metric_keys)


@router.get("/api/v1/research/admin/exports", response_model=list[dict])
def admin_exports(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    conn: Connection = Depends(get_conn),
) -> list[dict]:
    _require_admin(request, conn)
    return service.list_exports(conn, limit)
