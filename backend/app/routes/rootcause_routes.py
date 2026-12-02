"""Root-Cause Intelligence API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.ai.root_cause_engine import generate_root_cause_intelligence
from app.schemas import UserPublic
from app.services.auth_service import require_roles
from app.storage.storage_service import StorageError

router = APIRouter(tags=["Root-Cause Intelligence"])


@router.get(
    "/root-cause/analyze",
    summary="Generate evidence-based root-cause hypotheses (Staff/Manager)",
)
@router.get("/rootcause/analyze", include_in_schema=False)
def analyze_root_causes(
    include_sample: bool = Query(default=True),
    use_ai_refinement: bool = Query(default=True),
    _staff: UserPublic = Depends(require_roles("staff", "manager")),
):
    """Analyze repeated complaints, clusters, floor/dept hotspots, and recurrence to form hypotheses."""
    try:
        return generate_root_cause_intelligence(
            include_sample=include_sample,
            use_ai_refinement=use_ai_refinement,
        )
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))
