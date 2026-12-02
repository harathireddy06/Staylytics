"""Root-Cause Intelligence engine generating evidence-backed hypotheses."""

from __future__ import annotations

import json
import logging
import re
from collections import Counter
from typing import Any, Dict, List, Optional

from app.ai.complaint_clustering import analyze_complaint_dna
from app.config import get_settings
from app.storage.storage_service import StorageService, get_storage_service
from app.utils.helpers import extract_floor_from_room, parse_iso_datetime, utc_now_iso

logger = logging.getLogger(__name__)


def _confidence_label(score: float) -> str:
    if score >= 0.75:
        return "High"
    if score >= 0.5:
        return "Medium"
    return "Low"


def _time_of_day_bucket(ts_iso: Optional[str]) -> Optional[str]:
    if not ts_iso:
        return None
    try:
        hour = parse_iso_datetime(ts_iso).hour
    except Exception:
        return None
    if 6 <= hour < 12:
        return "Morning (06:00-12:00)"
    if 12 <= hour < 17:
        return "Afternoon (12:00-17:00)"
    if 17 <= hour < 22:
        return "Evening (17:00-22:00)"
    return "Night (22:00-06:00)"


def _infer_hypothesis_details(
    cluster: Dict[str, Any],
    cluster_complaints: List[Dict[str, Any]],
    prior_recoveries: List[Dict[str, Any]],
) -> Dict[str, Any]:
    sig = cluster.get("dna_signature", {})
    category = sig.get("primary_category", "Other")
    subcategory = sig.get("primary_subcategory", "General Issue")
    department = sig.get("primary_department", "Guest Relations Department")
    keywords = sig.get("keywords", [])
    floors = cluster.get("affected_floors", {})
    rooms = cluster.get("affected_rooms", [])
    time_win = cluster.get("time_window", {})

    dominant_floor = max(floors.items(), key=lambda x: x[1])[0] if floors else "Multiple Areas"
    floor_count = floors.get(dominant_floor, 0) if floors else 0
    total_count = len(cluster_complaints)

    # Check if previous resolved complaints or approved recoveries exist in same category/floor
    previously_resolved = [
        c["complaint_id"]
        for c in cluster_complaints
        if c.get("status") in ("Resolved", "Closed")
    ]
    unresolved = [
        c["complaint_id"]
        for c in cluster_complaints
        if c.get("status") not in ("Resolved", "Closed")
    ]
    related_recoveries = [
        r.get("recovery_id")
        for r in prior_recoveries
        if r.get("complaint_id") in set(cluster.get("complaint_ids", []))
    ]

    tod_counts = Counter(
        b for b in (_time_of_day_bucket(c.get("created_at")) for c in cluster_complaints) if b
    )
    peak_tod = tod_counts.most_common(1)[0] if tod_counts else None

    kw_text = ", ".join(keywords[:4]) if keywords else subcategory.lower()
    is_floor_concentrated = dominant_floor != "Common Area" and floor_count >= 2 and (floor_count / max(total_count, 1)) >= 0.5

    # Build grounded hypothesis text without overclaiming certainty
    if category == "Maintenance" and any(k in kw_text for k in ("cooling", "air", "conditioner", "temperature", "hvac", "warm", "ac")):
        if is_floor_concentrated:
            possible_root_cause = (
                f"Hypothesis: Shared HVAC chiller loop, central ducting, or floor-level thermostat/breaker issue on {dominant_floor}."
            )
        else:
            possible_root_cause = (
                "Hypothesis: Recurring preventive maintenance gap in room HVAC units (clogged filters, refrigerant loss, or thermostat calibration)."
            )
        recommended_investigation = (
            f"Inspect {dominant_floor} HVAC chiller valve pressure, condensate lines, and thermostat controls across rooms {', '.join(rooms[:5])}."
        )
        suggested_action = (
            "Schedule targeted HVAC riser/unit diagnostic, flush condensate drains, and perform preventive filter & sensor check across adjacent rooms."
        )
    elif category == "Maintenance" and any(k in kw_text for k in ("water", "shower", "pressure", "hot", "drain", "sink", "plumbing")):
        possible_root_cause = (
            f"Hypothesis: Shared hot-water riser, booster pump fluctuation, or mineral scaling affecting {dominant_floor} plumbing."
        )
        recommended_investigation = (
            f"Test water pressure and hot-water recirculation temperature on {dominant_floor} riser serving rooms {', '.join(rooms[:5])}."
        )
        suggested_action = (
            "Calibrate floor pressure-reducing valve, inspect hot-water circulation pump, and descale showerheads/drains proactively."
        )
    elif category == "Housekeeping":
        possible_root_cause = (
            f"Hypothesis: Room turnover inspection checklist gap or laundry/linen QC lapse{' concentrated on ' + dominant_floor if is_floor_concentrated else ''}."
        )
        recommended_investigation = (
            f"Audit housekeeping supervisor sign-off logs and linen batch quality for rooms {', '.join(rooms[:5])}."
        )
        suggested_action = (
            "Enforce mandatory supervisor room-readiness spot checks and separate stained linen batches prior to room stocking."
        )
    elif category in ("Room Service", "Food and Beverage"):
        tod_note = f" during {peak_tod[0]}" if peak_tod and peak_tod[1] >= 2 else ""
        possible_root_cause = (
            f"Hypothesis: Kitchen-to-room dispatch bottleneck, holding-equipment temperature loss, or order QC lapse{tod_note}."
        )
        recommended_investigation = (
            "Review kitchen ticket-to-delivery timestamps, buffet chafing temperatures, and peak-hour runner staffing."
        )
        suggested_action = (
            "Add peak-period runner coverage, verify thermal carrier usage, and introduce pre-dispatch order completeness checks."
        )
    elif category == "Staff Behavior":
        possible_root_cause = (
            f"Hypothesis: Shift-specific staffing stress, inconsistent guest-interaction standards, or knock-and-enter protocol non-compliance{(' during ' + peak_tod[0]) if peak_tod else ''}."
        )
        recommended_investigation = (
            "Cross-check shift rosters for affected timestamps and review SOP adherence for guest privacy and desk interactions."
        )
        suggested_action = (
            "Conduct targeted coaching on hospitality communication & room-entry SOPs, and rebalance peak shift coverage."
        )
    elif category == "Security":
        possible_root_cause = (
            f"Hypothesis: Aging door-lock batteries/strike-plate alignment or insufficient night corridor monitoring{' on ' + dominant_floor if is_floor_concentrated else ''}."
        )
        recommended_investigation = (
            f"Audit electronic lock battery health logs and keycard encoder calibration for rooms {', '.join(rooms[:5])}."
        )
        suggested_action = (
            "Proactively replace low-voltage lock batteries on affected floors and increase night patrol frequency."
        )
    else:
        possible_root_cause = (
            f"Hypothesis: Recurring operational friction in {category} ({subcategory}) indicated by {total_count} related complaints."
        )
        recommended_investigation = (
            f"Review {department} ticket logs and workflow handoffs for rooms {', '.join(rooms[:5])}."
        )
        suggested_action = (
            f"Coordinate a {department} process review and track resolution follow-ups to prevent repeat incidents."
        )

    # Confidence calculation grounded purely in available evidence
    sim_score = float(cluster.get("avg_internal_similarity", 0.5))
    volume_factor = min(total_count / 5.0, 1.0)
    geo_factor = (floor_count / total_count) if total_count else 0.0
    recurrence_bonus = 0.1 if (previously_resolved and unresolved) else 0.0
    confidence_score = round(
        min(0.95, 0.35 * sim_score + 0.35 * volume_factor + 0.20 * geo_factor + recurrence_bonus),
        2,
    )

    evidence_parts = [
        f"{total_count} semantically related '{subcategory}' complaints (avg similarity {cluster.get('avg_internal_similarity', 0):.2f})",
        f"rooms {', '.join(rooms)}",
    ]
    if is_floor_concentrated:
        evidence_parts.append(f"{floor_count}/{total_count} cases concentrated on {dominant_floor}")
    if time_win.get("span_hours") is not None:
        evidence_parts.append(f"spanning {time_win['span_hours']} hours")
    if peak_tod and peak_tod[1] >= 2:
        evidence_parts.append(f"peak window: {peak_tod[0]} ({peak_tod[1]} cases)")
    if previously_resolved and unresolved:
        evidence_parts.append(
            f"recurrence detected: {len(previously_resolved)} previously resolved ({', '.join(previously_resolved[:2])}) followed by {len(unresolved)} active complaints"
        )
    if related_recoveries:
        evidence_parts.append(f"{len(related_recoveries)} prior recovery simulation(s) logged")

    evidence_summary = "Observed from complaint records: " + "; ".join(evidence_parts) + "."

    return {
        "hypothesis_id": f"RC-{cluster.get('dna_id', '001')}",
        "is_confirmed_root_cause": False,
        "verification_status": "Hypothesis (Unconfirmed - Requires Technical/Operational Verification)",
        "possible_root_cause": possible_root_cause,
        "supporting_complaint_ids": cluster.get("complaint_ids", []),
        "evidence_summary": evidence_summary,
        "confidence_level": _confidence_label(confidence_score),
        "confidence_score": confidence_score,
        "recommended_investigation": recommended_investigation,
        "suggested_corrective_action": suggested_action,
        "evidence_metrics": {
            "category": category,
            "subcategory": subcategory,
            "department": department,
            "complaint_count": total_count,
            "affected_rooms": rooms,
            "affected_floors": floors,
            "time_window": time_win,
            "previously_resolved_count": len(previously_resolved),
            "active_unresolved_count": len(unresolved),
            "prior_recovery_actions_count": len(related_recoveries),
        },
    }


def _refine_hypotheses_with_llm(hypotheses: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Optionally enrich hypothesis wording with Gemini/OpenAI strictly from provided evidence."""
    if not hypotheses:
        return hypotheses
    settings = get_settings()
    provider = settings.active_ai_provider()
    if provider == "fallback":
        return hypotheses

    compact_evidence = [
        {
            "hypothesis_id": h["hypothesis_id"],
            "supporting_complaint_ids": h["supporting_complaint_ids"],
            "evidence_summary": h["evidence_summary"],
            "draft_hypothesis": h["possible_root_cause"],
            "draft_investigation": h["recommended_investigation"],
            "draft_action": h["suggested_corrective_action"],
        }
        for h in hypotheses[:5]
    ]
    prompt = (
        "You are a hotel operations root-cause analyst. Refine each draft hypothesis strictly using ONLY "
        "the supplied evidence_summary. Do NOT claim any hypothesis is a confirmed root cause; always frame "
        "as a plausible hypothesis requiring verification. Return JSON array of objects with keys: "
        "hypothesis_id, possible_root_cause, recommended_investigation, suggested_corrective_action.\n\n"
        f"Input:\n{json.dumps(compact_evidence)}"
    )

    try:
        raw = ""
        if provider == "gemini":
            from google import genai

            client = genai.Client(api_key=settings.GEMINI_API_KEY)
            resp = client.models.generate_content(model=settings.GEMINI_MODEL, contents=prompt)
            raw = getattr(resp, "text", "") or ""
        elif provider == "openai":
            from openai import OpenAI

            client = OpenAI(api_key=settings.OPENAI_API_KEY, timeout=15.0)
            resp = client.chat.completions.create(
                model=settings.OPENAI_MODEL,
                temperature=0.2,
                messages=[{"role": "user", "content": prompt}],
            )
            raw = resp.choices[0].message.content or ""

        match = re.search(r"\[.*\]", raw, re.DOTALL)
        if not match:
            return hypotheses
        refined_list = json.loads(match.group(0))
        by_id = {item.get("hypothesis_id"): item for item in refined_list if isinstance(item, dict)}
        for h in hypotheses:
            upd = by_id.get(h["hypothesis_id"])
            if upd:
                if upd.get("possible_root_cause"):
                    text = str(upd["possible_root_cause"]).strip()
                    if not text.lower().startswith("hypothesis"):
                        text = f"Hypothesis: {text}"
                    h["possible_root_cause"] = text
                if upd.get("recommended_investigation"):
                    h["recommended_investigation"] = str(upd["recommended_investigation"]).strip()
                if upd.get("suggested_corrective_action"):
                    h["suggested_corrective_action"] = str(upd["suggested_corrective_action"]).strip()
                h["ai_refined"] = True
    except Exception as exc:
        logger.warning("LLM refinement for root-cause hypotheses skipped (%s).", exc)
    return hypotheses


def generate_root_cause_intelligence(
    storage: Optional[StorageService] = None,
    include_sample: bool = True,
    use_ai_refinement: bool = True,
) -> Dict[str, Any]:
    """Analyze complaint clusters, recurrence, location, and time patterns to generate root-cause hypotheses."""
    store = storage or get_storage_service()
    all_complaints = store.get_all_records("complaints.json")
    if not include_sample:
        all_complaints = [c for c in all_complaints if not c.get("is_sample_data", False)]

    prior_recoveries = store.get_all_records("recovery_actions.json")
    dna_result = analyze_complaint_dna(storage=store, include_sample=include_sample)
    clusters = dna_result.get("clusters", [])

    complaints_by_id = {c["complaint_id"]: c for c in all_complaints if "complaint_id" in c}
    hypotheses: List[Dict[str, Any]] = []

    for cluster in clusters:
        members = [
            complaints_by_id[cid]
            for cid in cluster.get("complaint_ids", [])
            if cid in complaints_by_id
        ]
        if len(members) < 2:
            continue
        hypotheses.append(_infer_hypothesis_details(cluster, members, prior_recoveries))

    # Also check floor+department hotspots not already captured in a hypothesis
    captured_ids = {cid for h in hypotheses for cid in h.get("supporting_complaint_ids", [])}
    floor_dept_groups: Dict[tuple[str, str], List[Dict[str, Any]]] = {}
    for c in all_complaints:
        if c.get("complaint_id") in captured_ids:
            continue
        floor = c.get("floor") or extract_floor_from_room(c.get("room_number", ""))
        dept = c.get("department", "Guest Relations Department")
        floor_dept_groups.setdefault((floor, dept), []).append(c)

    extra_idx = 1
    for (floor, dept), group in floor_dept_groups.items():
        if len(group) >= 2:
            pseudo_cluster = {
                "dna_id": f"HOTSPOT-{extra_idx:03d}",
                "dna_signature": {
                    "primary_category": group[0].get("category", "Other"),
                    "primary_subcategory": f"{dept} Floor Concentration",
                    "primary_department": dept,
                    "keywords": [],
                },
                "complaint_ids": [c["complaint_id"] for c in group],
                "avg_internal_similarity": 0.6,
                "affected_floors": {floor: len(group)},
                "affected_rooms": sorted({str(c.get("room_number", "")) for c in group}),
                "time_window": {"span_hours": 0.0, "recent_burst": False},
            }
            hypotheses.append(_infer_hypothesis_details(pseudo_cluster, group, prior_recoveries))
            extra_idx += 1

    hypotheses.sort(key=lambda h: h.get("confidence_score", 0.0), reverse=True)

    if use_ai_refinement and hypotheses:
        hypotheses = _refine_hypotheses_with_llm(hypotheses)

    return {
        "generated_at": utc_now_iso(),
        "disclaimer": (
            "All root causes listed below are data-backed hypotheses requiring on-site "
            "technical or operational verification before confirmation."
        ),
        "total_complaints_evaluated": len(all_complaints),
        "hypothesis_count": len(hypotheses),
        "hypotheses": hypotheses,
        "department_hotspots": dna_result.get("department_patterns", {}),
        "floor_hotspots": dna_result.get("floor_patterns", {}),
    }
