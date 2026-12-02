"""Complaint listing, tracking, status transitions, and department routes."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.schemas import AssignmentOverrideRequest, StatusUpdateRequest, UserPublic
from app.services.assignment_service import list_departments
from app.services.auth_service import get_current_user, require_roles
from app.services.complaint_service import (
    ComplaintAccessDeniedError,
    ComplaintNotDeletableError,
    ComplaintNotFoundError,
    InvalidStatusTransitionError,
    delete_resolved_complaint,
    get_complaint,
    get_complaint_tracking,
    list_complaints,
    reassign_complaint,
    update_complaint_status,
)
from app.services.notification_service import get_recent_notifications
from app.storage.storage_service import StorageError

router = APIRouter(tags=["Tracking & Assignment"])


@router.get("/complaints", summary="List complaints with optional filters")
def get_all_complaints(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    category: Optional[str] = Query(default=None),
    department: Optional[str] = Query(default=None),
    urgency: Optional[str] = Query(default=None),
    floor: Optional[str] = Query(default=None),
    include_sample: bool = Query(default=True),
    current_user: UserPublic = Depends(get_current_user),
):
    """Retrieve stored complaints (guests see only their own; staff/managers see all)."""
    try:
        is_guest = current_user.role == "guest"
        assigned_department = (
            (current_user.department or "") if current_user.role == "staff" else None
        )
        items = list_complaints(
            status=status_filter,
            category=category,
            department=department,
            urgency=urgency,
            floor=floor,
            include_sample=False if is_guest else include_sample,
            owner_user_id=current_user.user_id if is_guest else None,
            assigned_department=assigned_department,
        )
        return {
            "total": len(items),
            "include_sample": False if is_guest else include_sample,
            "complaints": items,
        }
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.get("/complaints/{complaint_id}", summary="Get complaint details by ID")
def get_single_complaint(
    complaint_id: str,
    current_user: UserPublic = Depends(get_current_user),
):
    """Retrieve complaint metadata after checking guest ownership or staff department."""
    try:
        owner_filter = current_user.user_id if current_user.role == "guest" else None
        department_filter = (
            (current_user.department or "") if current_user.role == "staff" else None
        )
        return get_complaint(
            complaint_id,
            include_guest_pii=current_user.role in ("staff", "manager"),
            owner_user_id=owner_filter,
            department_filter=department_filter,
        )
    except ComplaintNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ComplaintAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.get("/complaints/{complaint_id}/track", summary="Track complaint status timeline")
def track_complaint(
    complaint_id: str,
    current_user: UserPublic = Depends(get_current_user),
):
    """Return status history timeline, SLA status, and valid next transitions."""
    try:
        owner_filter = current_user.user_id if current_user.role == "guest" else None
        department_filter = (
            (current_user.department or "") if current_user.role == "staff" else None
        )
        return get_complaint_tracking(
            complaint_id,
            owner_user_id=owner_filter,
            department_filter=department_filter,
        )
    except ComplaintNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ComplaintAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.patch("/complaints/{complaint_id}/status", summary="Update complaint status (Staff/Manager)")
def patch_complaint_status(
    complaint_id: str,
    payload: StatusUpdateRequest,
    current_user: UserPublic = Depends(require_roles("staff", "manager")),
):
    """Validate status transition and record timestamped status change."""
    try:
        effective_payload = payload.model_copy(
            update={"updated_by": current_user.full_name}
        )
        department_filter = (
            (current_user.department or "") if current_user.role == "staff" else None
        )
        updated = update_complaint_status(
            complaint_id, effective_payload, department_filter=department_filter
        )
        return {
            "message": f"Complaint status updated to '{updated['status']}'.",
            "complaint_id": complaint_id,
            "status": updated["status"],
            "updated_at": updated["updated_at"],
            "complaint": updated,
        }
    except ComplaintNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except InvalidStatusTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except ComplaintAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.patch(
    "/complaints/{complaint_id}/assign",
    summary="Manually reassign complaint department (Manager)",
)
def patch_complaint_assignment(
    complaint_id: str,
    payload: AssignmentOverrideRequest,
    _manager: UserPublic = Depends(require_roles("manager")),
):
    """Manually override department or priority assignment for a complaint."""
    try:
        updated = reassign_complaint(complaint_id, payload)
        return {
            "message": "Complaint assignment updated.",
            "complaint": updated,
        }
    except ComplaintNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.delete("/complaints/{complaint_id}", summary="Delete a resolved complaint (Manager)")
def delete_complaint(
    complaint_id: str,
    _manager: UserPublic = Depends(require_roles("manager")),
):
    """Permanently remove a resolved or closed complaint and invalidate its analysis."""
    try:
        return delete_resolved_complaint(complaint_id)
    except ComplaintNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ComplaintNotDeletableError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.get("/departments", summary="List configured hotel departments")
def get_departments(_current_user: UserPublic = Depends(get_current_user)):
    """Return configured hotel departments and SLA targets."""
    try:
        depts = list_departments()
        return {"total": len(depts), "departments": depts}
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.get("/notifications", summary="List recent department/status notifications (Staff/Manager)")
def get_notifications(
    limit: int = Query(default=30, ge=1, le=200),
    current_user: UserPublic = Depends(require_roles("staff", "manager")),
):
    """Return recent internal dispatch notifications."""
    items = get_recent_notifications(limit=limit)
    if current_user.role == "staff":
        accessible_ids = {
            complaint["complaint_id"]
            for complaint in list_complaints(
                include_sample=True,
                assigned_department=current_user.department or "",
            )
        }
        items = [item for item in items if item.get("complaint_id") in accessible_ids]
    return {"total": len(items), "notifications": items}
