"""Management Dashboard analytics and trends API routes."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Dict, List, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.ai.complaint_clustering import analyze_complaint_dna
from app.schemas import UserPublic
from app.services.assignment_service import list_departments
from app.services.auth_service import require_roles
from app.storage.storage_service import StorageError, get_storage_service
from app.utils.helpers import hours_between, parse_iso_datetime

router = APIRouter(prefix="/dashboard", tags=["Management Dashboard"])


def _filter_complaints(records: List[Dict[str, Any]], include_sample: bool) -> List[Dict[str, Any]]:
    if include_sample:
        return records
    return [r for r in records if not r.get("is_sample_data", False)]


@router.get("/summary", summary="Get executive dashboard KPIs and pattern summary (Staff/Manager)")
def get_dashboard_summary(
    include_sample: bool = Query(default=True),
    _staff: UserPublic = Depends(require_roles("staff", "manager")),
):
    """Return complaint KPIs, department/category breakdowns, recurring patterns, and recovery stats."""
    try:
        store = get_storage_service()
        all_records = store.get_all_records("complaints.json")
        complaints = _filter_complaints(all_records, include_sample=include_sample)
        recoveries = store.get_all_records("recovery_actions.json")
        feedback_list = store.get_all_records("feedback.json")

        total = len(complaints)
        real_count = sum(1 for c in all_records if not c.get("is_sample_data", False))
        sample_count = sum(1 for c in all_records if c.get("is_sample_data", False))

        resolved_statuses = {"Resolved", "Closed"}
        pending = sum(1 for c in complaints if c.get("status") not in resolved_statuses)
        resolved = sum(1 for c in complaints if c.get("status") in resolved_statuses)
        high_priority = sum(
            1
            for c in complaints
            if c.get("urgency") in ("High", "Critical")
            or c.get("priority") in ("High", "Immediate")
        )

        resolution_hours: List[float] = []
        for c in complaints:
            if c.get("status") in resolved_statuses and c.get("created_at") and c.get("resolved_at"):
                try:
                    resolution_hours.append(hours_between(c["created_at"], c["resolved_at"]))
                except Exception:
                    continue
        avg_res_hours = (
            round(sum(resolution_hours) / len(resolution_hours), 2)
            if resolution_hours
            else 0.0
        )

        dept_counts = dict(Counter(c.get("department", "Unknown") for c in complaints).most_common())
        cat_counts = dict(Counter(c.get("category", "Other") for c in complaints).most_common())
        urgency_counts = dict(Counter(c.get("urgency", "Medium") for c in complaints))
        status_counts = dict(Counter(c.get("status", "Submitted") for c in complaints))

        dna = analyze_complaint_dna(storage=store, include_sample=include_sample)
        clusters = dna.get("clusters", [])
        top_patterns = [
            {
                "dna_id": cl["dna_id"],
                "pattern_title": cl["pattern_title"],
                "complaint_count": cl["complaint_count"],
                "recurrence_score": cl["recurrence_score"],
                "severity_level": cl["severity_level"],
                "affected_rooms": cl["affected_rooms"],
                "primary_department": cl["dna_signature"]["primary_department"],
            }
            for cl in clusters[:5]
        ]

        approved_rec = [r for r in recoveries if r.get("approval_status") == "Approved"]
        pending_rec = [
            r for r in recoveries if r.get("approval_status") == "Pending Management Approval"
        ]
        selected_costs: List[float] = []
        for r in approved_rec:
            sel_id = r.get("selected_option_id")
            for opt in r.get("options", []):
                if opt.get("option_id") == sel_id:
                    selected_costs.append(float(opt.get("estimated_cost_usd", 0.0)))
                    break

        avg_rating = (
            round(
                sum(int(f.get("rating", 0)) for f in feedback_list) / len(feedback_list),
                2,
            )
            if feedback_list
            else None
        )

        return {
            "total_complaints": total,
            "real_complaint_count": real_count,
            "sample_complaint_count": sample_count,
            "pending_complaints": pending,
            "resolved_complaints": resolved,
            "high_priority_complaints": high_priority,
            "average_resolution_time_hours": avg_res_hours,
            "department_wise_count": dept_counts,
            "category_wise_count": cat_counts,
            "urgency_wise_count": urgency_counts,
            "status_wise_count": status_counts,
            "recurring_complaint_count": dna.get("recurring_complaint_count", 0),
            "most_common_complaint_patterns": top_patterns,
            "service_recovery_statistics": {
                "total_simulations": len(recoveries),
                "pending_approvals": len(pending_rec),
                "approved_actions": len(approved_rec),
                "average_approved_estimated_cost_usd": (
                    round(sum(selected_costs) / len(selected_costs), 2)
                    if selected_costs
                    else 0.0
                ),
                "feedback_count": len(feedback_list),
                "average_feedback_rating": avg_rating,
            },
        }
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.get(
    "/department-performance",
    summary="Get department-level complaint and resolution statistics (Staff/Manager)",
)
def get_department_performance(
    include_sample: bool = Query(default=True),
    _staff: UserPublic = Depends(require_roles("staff", "manager")),
):
    """Return resolution rate, SLA adherence, and volume metrics per department."""
    try:
        store = get_storage_service()
        complaints = _filter_complaints(
            store.get_all_records("complaints.json"), include_sample=include_sample
        )
        departments = list_departments(storage=store)

        grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for c in complaints:
            grouped[c.get("department", "Guest Relations Department")].append(c)

        # Include configured departments even if 0 complaints yet
        all_dept_names = list({d["department_name"] for d in departments} | set(grouped.keys()))
        performance: List[Dict[str, Any]] = []

        for dept_name in sorted(all_dept_names):
            items = grouped.get(dept_name, [])
            total = len(items)
            resolved_items = [c for c in items if c.get("status") in ("Resolved", "Closed")]
            pending_count = total - len(resolved_items)
            high_priority = sum(
                1 for c in items if c.get("urgency") in ("High", "Critical")
            )

            res_hours: List[float] = []
            within_sla = 0
            for c in resolved_items:
                if c.get("created_at") and c.get("resolved_at"):
                    try:
                        elapsed = hours_between(c["created_at"], c["resolved_at"])
                        res_hours.append(elapsed)
                        sla_target = c.get("assignment", {}).get("sla_hours", 4)
                        if elapsed <= sla_target:
                            within_sla += 1
                    except Exception:
                        continue

            avg_hours = round(sum(res_hours) / len(res_hours), 2) if res_hours else 0.0
            resolution_rate = round((len(resolved_items) / total) * 100.0, 1) if total else 0.0
            sla_rate = round((within_sla / len(res_hours)) * 100.0, 1) if res_hours else 0.0

            performance.append(
                {
                    "department": dept_name,
                    "total_complaints": total,
                    "pending_complaints": pending_count,
                    "resolved_complaints": len(resolved_items),
                    "high_priority_complaints": high_priority,
                    "resolution_rate_percent": resolution_rate,
                    "average_resolution_time_hours": avg_hours,
                    "sla_compliance_percent": sla_rate,
                }
            )

        performance.sort(key=lambda d: d["total_complaints"], reverse=True)
        return {"total_departments": len(performance), "departments": performance}
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.get("/trends", summary="Get complaint trends by day, week, or month (Staff/Manager)")
def get_complaint_trends(
    granularity: Literal["day", "week", "month"] = Query(default="day"),
    include_sample: bool = Query(default=True),
    _staff: UserPublic = Depends(require_roles("staff", "manager")),
):
    """Aggregate complaint volume, resolution counts, and urgent cases by day, week, or month."""
    try:
        store = get_storage_service()
        complaints = _filter_complaints(
            store.get_all_records("complaints.json"), include_sample=include_sample
        )

        buckets: Dict[str, Dict[str, int]] = defaultdict(
            lambda: {"total": 0, "resolved": 0, "pending": 0, "high_priority": 0}
        )

        for c in complaints:
            created = c.get("created_at")
            if not created:
                continue
            try:
                dt = parse_iso_datetime(created)
            except Exception:
                continue

            if granularity == "day":
                key = dt.strftime("%Y-%m-%d")
            elif granularity == "week":
                iso_year, iso_week, _ = dt.isocalendar()
                key = f"{iso_year}-W{iso_week:02d}"
            else:
                key = dt.strftime("%Y-%m")

            buckets[key]["total"] += 1
            if c.get("status") in ("Resolved", "Closed"):
                buckets[key]["resolved"] += 1
            else:
                buckets[key]["pending"] += 1
            if c.get("urgency") in ("High", "Critical"):
                buckets[key]["high_priority"] += 1

        series = [{"period": period, **buckets[period]} for period in sorted(buckets.keys())]
        return {
            "granularity": granularity,
            "total_periods": len(series),
            "trends": series,
        }
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))
