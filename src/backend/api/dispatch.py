"""Intelligent rule-based driver dispatch, recommendations, overrides, and audit history API."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from src.backend.dependencies import (
    get_backend_config,
    get_db,
    get_dispatch_service,
    require_manager_authorization,
)
from src.backend.schemas import (
    DispatchAnalyticsSummary,
    DispatchAssignmentResponse,
    DispatchConfirmRequest,
    DispatchPolicyResponse,
    DispatchPriority,
    DispatchRecommendationResponse,
    DispatchRequestCreate,
    DispatchRequestResponse,
    DispatchRequestStatus,
    PaginatedResponse,
)
from src.backend.services.dispatch_service import DispatchService


router = APIRouter(prefix="/api/dispatch", tags=["Smart Dispatch"])


@router.get(
    "/policy",
    response_model=DispatchPolicyResponse,
    summary="Get active prototype dispatch policy & rule weights",
)
def get_dispatch_policy(
    service: DispatchService = Depends(get_dispatch_service),
) -> DispatchPolicyResponse:
    return service.get_policy()


@router.get(
    "/analytics/summary",
    response_model=DispatchAnalyticsSummary,
    summary="Retrieve dispatch queue, override rate, and pending safety review KPIs",
)
def get_dispatch_analytics(
    db: Session = Depends(get_db),
    service: DispatchService = Depends(get_dispatch_service),
) -> DispatchAnalyticsSummary:
    return service.get_analytics_summary(db)


@router.get(
    "/history",
    response_model=PaginatedResponse[DispatchAssignmentResponse],
    summary="List confirmed and overridden dispatch assignment audit history",
)
def list_dispatch_history(
    request: Request,
    driver_id: Optional[str] = Query(default=None),
    request_id: Optional[str] = Query(default=None),
    limit: Optional[int] = Query(default=None, ge=1),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    service: DispatchService = Depends(get_dispatch_service),
) -> PaginatedResponse[DispatchAssignmentResponse]:
    cfg = get_backend_config(request).monitoring
    resolved_limit = min(limit or cfg.default_page_size, cfg.max_page_size)
    items, total = service.list_history(
        db,
        driver_id=driver_id,
        request_id=request_id,
        limit=resolved_limit,
        offset=offset,
    )
    return PaginatedResponse[DispatchAssignmentResponse](
        items=items, total=total, limit=resolved_limit, offset=offset
    )


@router.get(
    "/requests",
    response_model=PaginatedResponse[DispatchRequestResponse],
    summary="List dispatch requests with optional status and priority filters",
)
def list_dispatch_requests(
    request: Request,
    status_filter: Optional[DispatchRequestStatus] = Query(default=None, alias="status"),
    priority: Optional[DispatchPriority] = Query(default=None),
    limit: Optional[int] = Query(default=None, ge=1),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    service: DispatchService = Depends(get_dispatch_service),
) -> PaginatedResponse[DispatchRequestResponse]:
    cfg = get_backend_config(request).monitoring
    resolved_limit = min(limit or cfg.default_page_size, cfg.max_page_size)
    items, total = service.list_requests(
        db,
        status=status_filter.value if status_filter else None,
        priority=priority.value if priority else None,
        limit=resolved_limit,
        offset=offset,
    )
    return PaginatedResponse[DispatchRequestResponse](
        items=items, total=total, limit=resolved_limit, offset=offset
    )


@router.post(
    "/requests",
    response_model=DispatchRequestResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new route/assignment dispatch request (idempotent)",
)
def create_dispatch_request(
    payload: DispatchRequestCreate,
    _auth: str = Depends(require_manager_authorization),
    db: Session = Depends(get_db),
    service: DispatchService = Depends(get_dispatch_service),
) -> DispatchRequestResponse:
    return service.create_request(db, payload)


@router.get(
    "/requests/{request_id}",
    response_model=DispatchRequestResponse,
    summary="Fetch a dispatch request by ID",
)
def get_dispatch_request(
    request_id: str,
    db: Session = Depends(get_db),
    service: DispatchService = Depends(get_dispatch_service),
) -> DispatchRequestResponse:
    req = service.get_request(db, request_id)
    return DispatchRequestResponse.model_validate(req)


@router.get(
    "/requests/{request_id}/recommendations",
    response_model=DispatchRecommendationResponse,
    summary="Generate explainable rule-based driver recommendations for a dispatch request",
)
def get_dispatch_recommendations(
    request_id: str,
    broadcast: bool = Query(default=True),
    db: Session = Depends(get_db),
    service: DispatchService = Depends(get_dispatch_service),
) -> DispatchRecommendationResponse:
    return service.generate_recommendations(db, request_id, broadcast=broadcast)


@router.post(
    "/requests/{request_id}/confirm",
    response_model=DispatchAssignmentResponse,
    summary="Confirm top recommendation or record reasoned manager override",
)
def confirm_dispatch_assignment(
    request_id: str,
    payload: DispatchConfirmRequest,
    _auth: str = Depends(require_manager_authorization),
    db: Session = Depends(get_db),
    service: DispatchService = Depends(get_dispatch_service),
) -> DispatchAssignmentResponse:
    return service.confirm_assignment(db, request_id, payload)


@router.post(
    "/requests/{request_id}/complete",
    response_model=DispatchRequestResponse,
    summary="Mark an assigned dispatch request as COMPLETED",
)
def complete_dispatch_request(
    request_id: str,
    _auth: str = Depends(require_manager_authorization),
    db: Session = Depends(get_db),
    service: DispatchService = Depends(get_dispatch_service),
) -> DispatchRequestResponse:
    return service.complete_request(db, request_id)
