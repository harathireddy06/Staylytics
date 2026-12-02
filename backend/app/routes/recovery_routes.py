"""AI Service Recovery Simulator and management approval routes."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.ai.recovery_simulator import (
    approve_recovery_action,
    list_recovery_actions,
    reject_recovery_action,
    simulate_recovery,
)
from app.schemas import (
    RecoveryApproveRequest,
    RecoveryRejectRequest,
    RecoverySimulateRequest,
    UserPublic,
)
from app.services.auth_service import require_roles
from app.services.complaint_service import (
    ComplaintAccessDeniedError,
    ComplaintNotFoundError,
    get_complaint,
    list_complaints,
)
from app.storage.storage_service import StorageError, get_storage_service

router = APIRouter(prefix="/recovery", tags=["Service Recovery Simulator"])


@router.post(
    "/simulate",
    status_code=status.HTTP_201_CREATED,
    summary="Simulate and score service recovery options (Staff/Manager)",
)
def simulate_recovery_options(
    payload: RecoverySimulateRequest,
    current_user: UserPublic = Depends(require_roles("staff", "manager")),
):
    """Generate and score service recovery options awaiting management approval."""
    try:
        effective_payload = payload
        if current_user.role == "staff":
            if not payload.complaint_id:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Staff must select an authorized complaint before simulating recovery.",
                )
            get_complaint(
                payload.complaint_id,
                department_filter=current_user.department or "",
            )
            effective_payload = payload.model_copy(
                update={
                    "complaint_description": None,
                    "room_number": None,
                    "category": None,
                    "urgency": None,
                    "guest_tier": "Standard",
                }
            )
        return simulate_recovery(effective_payload)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ComplaintNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ComplaintAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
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
            update={"approved_by": manager.full_name}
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


@router.post(
    "/reject",
    status_code=status.HTTP_200_OK,
    summary="Reject a pending recovery simulation (Manager only)",
)
def reject_recovery(
    payload: RecoveryRejectRequest,
    manager: UserPublic = Depends(require_roles("manager")),
):
    """Record a manager's rejection of a recovery simulation."""
    try:
        updated = reject_recovery_action(
            recovery_id=payload.recovery_id,
            rejected_by=manager.full_name,
            rejection_notes=payload.rejection_notes,
        )
        return {
            "message": "Service recovery plan rejected by management.",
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
    current_user: UserPublic = Depends(require_roles("staff", "manager")),
):
    """Retrieve simulated and approved recovery actions."""
    try:
        items = list_recovery_actions(
            complaint_id=complaint_id,
            storage=get_storage_service(),
        )
        if current_user.role == "staff":
            visible_ids = {
                item["complaint_id"]
                for item in list_complaints(
                    assigned_department=current_user.department or "",
                    include_sample=True,
                )
            }
            items = [
                item for item in items if item.get("complaint_id") in visible_ids
            ]
        return {"total": len(items), "recovery_actions": items}
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))
