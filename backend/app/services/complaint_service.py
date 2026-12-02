"""Core complaint lifecycle, validation, tracking, and sample-data management service."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from app.ai.complaint_classifier import classify_complaint
from app.ai.ml_predictor import predict_operations_risk
from app.config import DATA_DIR
from app.schemas import (
    VALID_STATUS_TRANSITIONS,
    AssignmentOverrideRequest,
    ComplaintCreate,
    ComplaintRecord,
    ComplaintStatus,
    DepartmentAssignment,
    StatusHistoryEntry,
    StatusUpdateRequest,
)
from app.services.assignment_service import assign_department, list_departments
from app.services.notification_service import (
    notify_department_assignment,
    notify_status_change,
)
from app.storage.storage_service import (
    StorageRecordConditionError,
    StorageService,
    get_storage_service,
)
from app.utils.helpers import (
    extract_floor_from_room,
    generate_complaint_id,
    hours_between,
    mask_guest_name,
    utc_now_iso,
)


class ComplaintNotFoundError(Exception):
    """Raised when a complaint ID cannot be located."""


class ComplaintAccessDeniedError(Exception):
    """Raised when a user tries to access a complaint outside their scope."""


class InvalidStatusTransitionError(Exception):
    """Raised when a requested status transition violates workflow rules."""


class ComplaintNotDeletableError(Exception):
    """Raised when a complaint has not reached a deletable status."""


def complaint_matches_department(
    complaint: Dict[str, Any], department: Optional[str]
) -> bool:
    """Match an employee department to a complaint's assigned name or identifier."""
    if department is None:
        return True
    requested = department.strip().casefold()
    if not requested:
        return False
    assigned = {
        str(complaint.get("department") or "").strip().casefold(),
        str(complaint.get("department_id") or "").strip().casefold(),
    }
    return requested in assigned


def submit_complaint(
    payload: ComplaintCreate,
    storage: Optional[StorageService] = None,
    submitted_by_user_id: Optional[str] = None,
) -> ComplaintRecord:
    """Validate, classify via AI, auto-assign department, and persist a new complaint."""
    store = storage or get_storage_service()
    existing = store.get_all_records("complaints.json")
    existing_ids = {c.get("complaint_id") for c in existing if isinstance(c, dict)}

    complaint_id = generate_complaint_id(existing_ids)
    now_iso = utc_now_iso()

    # Step 1: AI classification (returns structured, backend-validated result)
    classification = classify_complaint(
        description=payload.description,
        room_number=payload.room_number,
    )

    # Step 2: Rule-validated automatic department assignment
    assignment = assign_department(
        category=classification.category,
        urgency=classification.urgency,
        storage=store,
    )

    floor = extract_floor_from_room(payload.room_number)
    initial_status: ComplaintStatus = "Assigned"
    ml_predictions = predict_operations_risk(
        description=payload.description,
        category=classification.category,
        urgency=classification.urgency,
        department=assignment.department_name,
        room_number=payload.room_number,
        sla_hours=assignment.sla_hours,
    )

    history = [
        StatusHistoryEntry(
            status="Submitted",
            timestamp=now_iso,
            updated_by="Guest Portal",
            notes="Complaint received and validated.",
        ),
        StatusHistoryEntry(
            status="Assigned",
            timestamp=now_iso,
            updated_by="Auto-Router",
            notes=assignment.assignment_reason,
        ),
    ]

    record = ComplaintRecord(
        complaint_id=complaint_id,
        submitted_by_user_id=submitted_by_user_id,
        guest_name=payload.guest_name,
        guest_display_name=mask_guest_name(payload.guest_name),
        room_number=payload.room_number,
        floor=floor,
        description=payload.description,
        image_path=payload.image_path,
        category=classification.category,
        subcategory=classification.subcategory,
        department=assignment.department_name,
        department_id=assignment.department_id,
        urgency=classification.urgency,
        sentiment=classification.sentiment,
        summary=classification.summary,
        status=initial_status,
        priority=assignment.priority,
        classification_source=classification.source,
        assignment=assignment,
        status_history=history,
        ml_predictions=ml_predictions,
        is_sample_data=False,
        created_at=now_iso,
        updated_at=now_iso,
        resolved_at=None,
    )

    record_dict = record.model_dump()
    store.add_record("complaints.json", record_dict, id_field="complaint_id")
    notify_department_assignment(record_dict)
    return record


def sanitize_complaint_for_response(
    complaint: Dict[str, Any], include_guest_pii: bool = False
) -> Dict[str, Any]:
    """Return complaint dictionary while protecting guest PII unless explicitly requested."""
    copy = dict(complaint)
    if not include_guest_pii:
        copy["guest_name"] = copy.get("guest_display_name") or mask_guest_name(
            copy.get("guest_name")
        )
    return copy


def list_complaints(
    storage: Optional[StorageService] = None,
    status: Optional[str] = None,
    category: Optional[str] = None,
    department: Optional[str] = None,
    urgency: Optional[str] = None,
    floor: Optional[str] = None,
    include_sample: bool = True,
    include_guest_pii: bool = False,
    owner_user_id: Optional[str] = None,
    assigned_department: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """List complaints with optional filtering, sorted newest first."""
    store = storage or get_storage_service()
    records = store.get_all_records("complaints.json")

    filtered: List[Dict[str, Any]] = []
    for rec in records:
        if owner_user_id is not None and rec.get("submitted_by_user_id") != owner_user_id:
            continue
        if assigned_department is not None and not complaint_matches_department(
            rec, assigned_department
        ):
            continue
        if not include_sample and rec.get("is_sample_data", False):
            continue
        if status and rec.get("status", "").lower() != status.lower():
            continue
        if category and rec.get("category", "").lower() != category.lower():
            continue
        if department and department.lower() not in rec.get("department", "").lower():
            continue
        if urgency and rec.get("urgency", "").lower() != urgency.lower():
            continue
        if floor and rec.get("floor", "").lower() != floor.lower():
            continue
        filtered.append(sanitize_complaint_for_response(rec, include_guest_pii=include_guest_pii))

    filtered.sort(key=lambda r: r.get("created_at", ""), reverse=True)
    return filtered


def get_complaint(
    complaint_id: str,
    storage: Optional[StorageService] = None,
    include_guest_pii: bool = False,
    owner_user_id: Optional[str] = None,
    department_filter: Optional[str] = None,
) -> Dict[str, Any]:
    """Fetch a single complaint by ID or raise ComplaintNotFoundError / ComplaintAccessDeniedError."""
    store = storage or get_storage_service()
    record = store.get_record_by_id("complaints.json", complaint_id, id_field="complaint_id")
    if not record:
        raise ComplaintNotFoundError(f"Complaint '{complaint_id}' was not found.")
    if owner_user_id is not None and record.get("submitted_by_user_id") != owner_user_id:
        raise ComplaintAccessDeniedError(
            f"You do not have permission to access complaint '{complaint_id}'."
        )
    if department_filter is not None and not complaint_matches_department(
        record, department_filter
    ):
        raise ComplaintAccessDeniedError(
            f"You do not have permission to access complaint '{complaint_id}'."
        )
    return sanitize_complaint_for_response(record, include_guest_pii=include_guest_pii)


def get_complaint_tracking(
    complaint_id: str,
    storage: Optional[StorageService] = None,
    owner_user_id: Optional[str] = None,
    department_filter: Optional[str] = None,
) -> Dict[str, Any]:
    """Return detailed status timeline, SLA status, and tracking metadata."""
    store = storage or get_storage_service()
    record = store.get_record_by_id("complaints.json", complaint_id, id_field="complaint_id")
    if not record:
        raise ComplaintNotFoundError(f"Complaint '{complaint_id}' was not found.")
    if owner_user_id is not None and record.get("submitted_by_user_id") != owner_user_id:
        raise ComplaintAccessDeniedError(
            f"You do not have permission to track complaint '{complaint_id}'."
        )
    if department_filter is not None and not complaint_matches_department(
        record, department_filter
    ):
        raise ComplaintAccessDeniedError(
            f"You do not have permission to track complaint '{complaint_id}'."
        )

    current_status = record.get("status", "Submitted")
    allowed_next = VALID_STATUS_TRANSITIONS.get(current_status, [])
    created_at = record.get("created_at")
    end_ts = record.get("resolved_at") or utc_now_iso()
    elapsed_hours = hours_between(created_at, end_ts) if created_at else 0.0
    sla_hours = record.get("assignment", {}).get("sla_hours", 4)

    return {
        "complaint_id": record["complaint_id"],
        "room_number": record.get("room_number"),
        "floor": record.get("floor"),
        "category": record.get("category"),
        "department": record.get("department"),
        "urgency": record.get("urgency"),
        "priority": record.get("priority"),
        "current_status": current_status,
        "allowed_next_statuses": allowed_next,
        "sla_hours": sla_hours,
        "elapsed_hours": elapsed_hours,
        "sla_breached": (current_status not in ("Resolved", "Closed")) and (elapsed_hours > sla_hours),
        "is_sample_data": record.get("is_sample_data", False),
        "created_at": created_at,
        "updated_at": record.get("updated_at"),
        "resolved_at": record.get("resolved_at"),
        "status_history": record.get("status_history", []),
    }


def update_complaint_status(
    complaint_id: str,
    payload: StatusUpdateRequest,
    storage: Optional[StorageService] = None,
    department_filter: Optional[str] = None,
) -> Dict[str, Any]:
    """Validate status transition and append timestamped status history."""
    store = storage or get_storage_service()
    record = store.get_record_by_id("complaints.json", complaint_id, id_field="complaint_id")
    if not record:
        raise ComplaintNotFoundError(f"Complaint '{complaint_id}' was not found.")
    if department_filter is not None and not complaint_matches_department(
        record, department_filter
    ):
        raise ComplaintAccessDeniedError(
            f"You do not have permission to update complaint '{complaint_id}'."
        )

    current_status = record.get("status", "Submitted")
    new_status = payload.status

    if new_status == current_status:
        raise InvalidStatusTransitionError(
            f"Complaint '{complaint_id}' is already in '{current_status}' status."
        )

    allowed = VALID_STATUS_TRANSITIONS.get(current_status, [])
    if new_status not in allowed:
        allowed_desc = ", ".join(allowed) if allowed else "none (terminal state)"
        raise InvalidStatusTransitionError(
            f"Invalid status transition from '{current_status}' to '{new_status}'. "
            f"Allowed next statuses: {allowed_desc}."
        )

    now_iso = utc_now_iso()
    history = list(record.get("status_history", []))
    history.append(
        StatusHistoryEntry(
            status=new_status,
            timestamp=now_iso,
            updated_by=payload.updated_by,
            notes=payload.notes,
        ).model_dump()
    )

    updates: Dict[str, Any] = {
        "status": new_status,
        "updated_at": now_iso,
        "status_history": history,
    }
    if new_status == "Resolved" and not record.get("resolved_at"):
        updates["resolved_at"] = now_iso
    elif new_status == "Closed" and not record.get("resolved_at"):
        updates["resolved_at"] = now_iso

    updated = store.update_record(
        "complaints.json", complaint_id, updates, id_field="complaint_id"
    )
    if not updated:
        raise ComplaintNotFoundError(f"Complaint '{complaint_id}' could not be updated.")

    notify_status_change(complaint_id, current_status, new_status, payload.updated_by)
    return sanitize_complaint_for_response(updated)


def reassign_complaint(
    complaint_id: str,
    payload: AssignmentOverrideRequest,
    storage: Optional[StorageService] = None,
) -> Dict[str, Any]:
    """Manually reassign a complaint to another department or priority."""
    store = storage or get_storage_service()
    record = store.get_record_by_id("complaints.json", complaint_id, id_field="complaint_id")
    if not record:
        raise ComplaintNotFoundError(f"Complaint '{complaint_id}' was not found.")
    departments = list_departments(storage=store)
    chosen_dept = None
    if payload.department_id:
        chosen_dept = next(
            (d for d in departments if d.get("department_id") == payload.department_id), None
        )
    elif payload.department_name:
        chosen_dept = next(
            (
                d
                for d in departments
                if payload.department_name.lower() in d.get("department_name", "").lower()
            ),
            None,
        )

    existing_assignment = dict(record.get("assignment", {}))
    dept_id = (
        chosen_dept["department_id"]
        if chosen_dept
        else existing_assignment.get("department_id", record.get("department_id"))
    )
    dept_name = (
        chosen_dept["department_name"]
        if chosen_dept
        else (payload.department_name or record.get("department"))
    )
    priority = payload.priority or record.get("priority", "Elevated")
    now_iso = utc_now_iso()

    new_assignment = DepartmentAssignment(
        department_id=dept_id,
        department_name=dept_name,
        priority=priority,
        sla_hours=existing_assignment.get("sla_hours", 4),
        assigned_at=now_iso,
        assignment_reason=payload.notes or f"Manually reassigned to {dept_name}.",
        escalation_required=priority in ("High", "Immediate"),
    ).model_dump()

    updated = store.update_record(
        "complaints.json",
        complaint_id,
        {
            "department": dept_name,
            "department_id": dept_id,
            "priority": priority,
            "assignment": new_assignment,
            "updated_at": now_iso,
        },
        id_field="complaint_id",
    )
    return sanitize_complaint_for_response(updated or record)


def delete_resolved_complaint(
    complaint_id: str,
    storage: Optional[StorageService] = None,
) -> Dict[str, Any]:
    """Delete only resolved complaints and invalidate derived semantic analysis."""
    store = storage or get_storage_service()
    record = store.get_record_by_id("complaints.json", complaint_id, id_field="complaint_id")
    if not record:
        raise ComplaintNotFoundError(f"Complaint '{complaint_id}' was not found.")
    if record.get("status") not in ("Resolved", "Closed"):
        raise ComplaintNotDeletableError(
            "Only resolved or closed complaints can be deleted."
        )

    patterns = store.read_json("complaint_patterns.json")
    if not isinstance(patterns, dict):
        patterns = {}
    cache = patterns.get("embedding_cache", {})
    if isinstance(cache, dict):
        cache.pop(complaint_id, None)
    patterns.update(
        {
            "generated_at": None,
            "total_complaints_analyzed": 0,
            "cluster_count": 0,
            "recurring_complaint_count": 0,
            "clusters": [],
            "similarity_pairs": [],
            "department_patterns": {},
            "floor_patterns": {},
            "category_patterns": {},
            "embedding_cache": cache if isinstance(cache, dict) else {},
        }
    )
    store.write_json("complaint_patterns.json", patterns)

    try:
        deleted = store.delete_record(
            "complaints.json",
            complaint_id,
            id_field="complaint_id",
            condition=lambda item: item.get("status") in ("Resolved", "Closed"),
        )
    except StorageRecordConditionError as exc:
        raise ComplaintNotDeletableError(
            "Only resolved or closed complaints can be deleted."
        ) from exc
    if not deleted:
        raise ComplaintNotFoundError(f"Complaint '{complaint_id}' was not found.")

    return {
        "message": "Resolved complaint deleted successfully.",
        "complaint_id": complaint_id,
        "status": deleted.get("status"),
    }


def seed_sample_complaints(
    storage: Optional[StorageService] = None,
    force: bool = False,
) -> int:
    """Load sample complaints from data/sample_complaints.json into storage if empty or forced."""
    store = storage or get_storage_service()
    sample_path = DATA_DIR / "sample_complaints.json"
    if not sample_path.exists():
        return 0

    existing = store.get_all_records("complaints.json")
    if existing and not force:
        return 0

    sample_records = json.loads(sample_path.read_text(encoding="utf-8"))
    if not isinstance(sample_records, list):
        return 0

    if not existing:
        for item in sample_records:
            item["is_sample_data"] = True
        store.write_json("complaints.json", sample_records)
        return len(sample_records)

    # Merge sample records that aren't already present while preserving real complaints
    existing_ids = {r.get("complaint_id") for r in existing if isinstance(r, dict)}
    added = 0
    for item in sample_records:
        if item.get("complaint_id") not in existing_ids:
            item["is_sample_data"] = True
            existing.append(item)
            added += 1
    if added:
        store.write_json("complaints.json", existing)
    return added
