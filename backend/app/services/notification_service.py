"""Department and escalation notification service."""

from __future__ import annotations

import logging
from typing import Any, Dict, List

from app.utils.helpers import utc_now_iso

logger = logging.getLogger(__name__)

# In-memory recent notification dispatch log for hackathon visibility/auditing
_DISPATCH_LOG: List[Dict[str, Any]] = []


def notify_department_assignment(complaint: Dict[str, Any]) -> Dict[str, Any]:
    """Emit structured alert event when a complaint is routed to a department."""
    event = {
        "event_type": "DEPARTMENT_ASSIGNED",
        "complaint_id": complaint.get("complaint_id"),
        "department": complaint.get("department"),
        "department_id": complaint.get("department_id"),
        "room_number": complaint.get("room_number"),
        "priority": complaint.get("priority"),
        "urgency": complaint.get("urgency"),
        "escalation_required": complaint.get("assignment", {}).get(
            "escalation_required", False
        ),
        "timestamp": utc_now_iso(),
    }
    _DISPATCH_LOG.append(event)
    if len(_DISPATCH_LOG) > 200:
        del _DISPATCH_LOG[:-200]

    logger.info(
        "Notification dispatched: %s -> %s (priority=%s, room=%s)",
        event["complaint_id"],
        event["department"],
        event["priority"],
        event["room_number"],
    )
    return event


def notify_status_change(
    complaint_id: str, old_status: str, new_status: str, updated_by: str
) -> Dict[str, Any]:
    """Emit structured alert event when a complaint status changes."""
    event = {
        "event_type": "STATUS_UPDATED",
        "complaint_id": complaint_id,
        "old_status": old_status,
        "new_status": new_status,
        "updated_by": updated_by,
        "timestamp": utc_now_iso(),
    }
    _DISPATCH_LOG.append(event)
    if len(_DISPATCH_LOG) > 200:
        del _DISPATCH_LOG[:-200]
    return event


def get_recent_notifications(limit: int = 50) -> List[Dict[str, Any]]:
    """Return recent notification events (newest first)."""
    return list(reversed(_DISPATCH_LOG[-limit:]))
