"""Automatic department assignment and SLA priority calculation."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.schemas import DepartmentAssignment
from app.storage.storage_service import StorageService, get_storage_service
from app.utils.helpers import utc_now_iso

DEFAULT_DEPARTMENT_BY_CATEGORY: Dict[str, Dict[str, Any]] = {
    "Maintenance": {
        "department_id": "DEPT-MAINT",
        "department_name": "Maintenance Department",
        "default_sla_hours": 4,
        "urgent_sla_hours": 1,
    },
    "Housekeeping": {
        "department_id": "DEPT-HK",
        "department_name": "Housekeeping Department",
        "default_sla_hours": 3,
        "urgent_sla_hours": 1,
    },
    "Food and Beverage": {
        "department_id": "DEPT-FNB",
        "department_name": "Food and Beverage Department",
        "default_sla_hours": 2,
        "urgent_sla_hours": 1,
    },
    "Front Office": {
        "department_id": "DEPT-FO",
        "department_name": "Front Office Department",
        "default_sla_hours": 2,
        "urgent_sla_hours": 1,
    },
    "Staff Behavior": {
        "department_id": "DEPT-HR-FO",
        "department_name": "Front Office / HR",
        "default_sla_hours": 4,
        "urgent_sla_hours": 1,
    },
    "Room Service": {
        "department_id": "DEPT-RS",
        "department_name": "Room Service Department",
        "default_sla_hours": 1,
        "urgent_sla_hours": 1,
    },
    "Security": {
        "department_id": "DEPT-SEC",
        "department_name": "Security Department",
        "default_sla_hours": 1,
        "urgent_sla_hours": 1,
    },
    "Other": {
        "department_id": "DEPT-GR",
        "department_name": "Guest Relations Department",
        "default_sla_hours": 4,
        "urgent_sla_hours": 2,
    },
}

URGENCY_TO_PRIORITY: Dict[str, str] = {
    "Low": "Normal",
    "Medium": "Elevated",
    "High": "High",
    "Critical": "Immediate",
}


def _find_department_config(
    category: str, departments: List[Dict[str, Any]]
) -> Dict[str, Any]:
    for dept in departments:
        if category in dept.get("categories", []):
            return dept
    return DEFAULT_DEPARTMENT_BY_CATEGORY.get(
        category, DEFAULT_DEPARTMENT_BY_CATEGORY["Other"]
    )


def assign_department(
    category: str,
    urgency: str,
    storage: Optional[StorageService] = None,
) -> DepartmentAssignment:
    """Assign complaint to the matching department with urgency-based priority and SLA."""
    store = storage or get_storage_service()
    departments = store.get_all_records("departments.json")
    dept = _find_department_config(category, departments)

    priority = URGENCY_TO_PRIORITY.get(urgency, "Elevated")
    is_urgent = urgency in ("High", "Critical")
    sla_hours = int(
        dept.get("urgent_sla_hours", 1)
        if is_urgent
        else dept.get("default_sla_hours", 4)
    )

    return DepartmentAssignment(
        department_id=dept["department_id"],
        department_name=dept["department_name"],
        priority=priority,  # type: ignore[arg-type]
        sla_hours=sla_hours,
        assigned_at=utc_now_iso(),
        assignment_reason=(
            f"Auto-assigned {category} complaint with {urgency} urgency "
            f"to {dept['department_name']}."
        ),
        escalation_required=is_urgent,
    )


def list_departments(storage: Optional[StorageService] = None) -> List[Dict[str, Any]]:
    """Return configured hotel departments."""
    store = storage or get_storage_service()
    departments = store.get_all_records("departments.json")
    if departments:
        return departments
    return list(DEFAULT_DEPARTMENT_BY_CATEGORY.values())
