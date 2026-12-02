"""AI Service Recovery Simulator and management approval routes."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.ai.recovery_simulator import (
    approve_recovery_action,
    list_recovery_actions,
    simulate_recovery,
)
from app.schemas import RecoveryApproveRequest, RecoverySimulateRequest, UserPublic
from app.services.auth_service import require_roles
from app.storage.storage_service import StorageError

router = APIRouter(prefix="/recovery", tags=["Service Recovery Simulator"])


@router.post(
    "/simulate",
    status_code=status.HTTP_201_CREATED,
    summary="Simulate and score service recovery options (Staff/Manager)",
)
def simulate_recovery_options(
    payload: RecoverySimulateRequest,
    _staff: UserPublic = Depends(require_roles("staff", "manager")),
):
    """Generate and score service recovery options awaiting management approval."""
    try:
        return simulate_recovery(payload)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.post(
    "/approve",
    status_code=status.HTTP_200_OK,
    summary="Approve a simulated service recovery option (Manager only)",
)
def approve_recovery(
    payload: RecoveryApproveRequest,
    manager: UserPublic = Depends(require_roles("manager")),
):
    """Finalize a recovery action after explicit management approval."""
    try:
        effective_payload = payload.model_copy(
            update={"approved_by": payload.approved_by or manager.full_name}
        )
        updated = approve_recovery_action(effective_payload)
        return {
            "message": "Service recovery plan approved by management.",
            "recovery": updated,
        }
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.get("/actions", summary="List service recovery simulations and approvals (Staff/Manager)")
def get_recovery_actions(
    complaint_id: Optional[str] = Query(default=None),
    _staff: UserPublic = Depends(require_roles("staff", "manager")),
):
    """Retrieve simulated and approved recovery actions."""
    try:
        items = list_recovery_actions(complaint_id=complaint_id)
        return {"total": len(items), "recovery_actions": items}
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))
