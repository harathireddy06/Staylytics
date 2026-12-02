"""AI Service Recovery Simulator with rule-based scoring and approval gating."""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Optional

from app.ai.complaint_classifier import classify_with_rules
from app.config import get_settings
from app.schemas import RecoveryApproveRequest, RecoverySimulateRequest
from app.storage.storage_service import StorageService, get_storage_service
from app.utils.helpers import generate_id, utc_now_iso

logger = logging.getLogger(__name__)

# Configurable hackathon baseline estimates (explicitly labeled as sample estimates)
SAMPLE_RECOVERY_CONFIG: Dict[str, Any] = {
    "estimate_disclaimer": (
        "Configurable Hackathon Sample Estimate — costs, resolution times, and room moves "
        "are indicative baselines and do not reflect live PMS room inventory or official hotel pricing."
    ),
    "tier_multipliers": {
        "Standard": {"satisfaction_boost": 0, "cost_multiplier": 1.0},
        "Loyalty Member": {"satisfaction_boost": 4, "cost_multiplier": 1.1},
        "VIP": {"satisfaction_boost": 7, "cost_multiplier": 1.25},
    },
    "scoring_weights": {
        "guest_satisfaction": 0.35,
        "feasibility": 0.25,
        "low_recurrence_risk": 0.20,
        "speed": 0.12,
        "cost_efficiency": 0.08,
    },
}

_RECOVERY_TEMPLATES: Dict[str, List[Dict[str, Any]]] = {
    "Maintenance": [
        {
            "key": "repair_direct",
            "title": "Immediate Technical Repair Dispatch",
            "description": "Dispatch duty engineer immediately to diagnose and repair the reported room equipment fault.",
            "estimated_resolution_time_minutes": 45,
            "estimated_cost_usd": 25.0,
            "guest_satisfaction_potential": 74,
            "recurrence_risk": 32,
            "operational_feasibility": 92,
            "approval_level": "Supervisor",
        },
        {
            "key": "room_change",
            "title": "Relocate Guest to Comparable / Upgraded Room",
            "description": "Offer immediate relocation to an inspected room on a different floor (subject to live front-desk availability).",
            "estimated_resolution_time_minutes": 20,
            "estimated_cost_usd": 65.0,
            "guest_satisfaction_potential": 86,
            "recurrence_risk": 14,
            "operational_feasibility": 72,
            "approval_level": "Front Office Manager",
        },
        {
            "key": "repair_plus_comp",
            "title": "Priority Repair + Approved Goodwill Amenity",
            "description": "Expedite engineering repair within 30 minutes and pair with a manager-approved dining/breakfast credit.",
            "estimated_resolution_time_minutes": 35,
            "estimated_cost_usd": 55.0,
            "guest_satisfaction_potential": 91,
            "recurrence_risk": 22,
            "operational_feasibility": 85,
            "approval_level": "Duty Manager",
        },
    ],
    "Housekeeping": [
        {
            "key": "deep_reclean",
            "title": "Immediate Housekeeping Re-Service & Linen Swap",
            "description": "Send senior housekeeping attendant for full linen replacement, sanitization, and supervisor sign-off.",
            "estimated_resolution_time_minutes": 25,
            "estimated_cost_usd": 15.0,
            "guest_satisfaction_potential": 78,
            "recurrence_risk": 24,
            "operational_feasibility": 95,
            "approval_level": "Executive Housekeeper",
        },
        {
            "key": "room_move_clean",
            "title": "Move Guest to Freshly Inspected Room",
            "description": "Transfer guest to a supervisor-inspected room immediately while original room undergoes deep audit.",
            "estimated_resolution_time_minutes": 20,
            "estimated_cost_usd": 60.0,
            "guest_satisfaction_potential": 88,
            "recurrence_risk": 12,
            "operational_feasibility": 70,
            "approval_level": "Front Office Manager",
        },
        {
            "key": "reclean_plus_amenity",
            "title": "Express Re-Clean + Welcome Amenity & Apology Note",
            "description": "Complete deep refresh within 25 minutes and deliver a complimentary fruit/beverage amenity with duty manager follow-up.",
            "estimated_resolution_time_minutes": 25,
            "estimated_cost_usd": 35.0,
            "guest_satisfaction_potential": 89,
            "recurrence_risk": 18,
            "operational_feasibility": 88,
            "approval_level": "Duty Manager",
        },
    ],
    "Food and Beverage": [
        {
            "key": "fresh_remake",
            "title": "Immediate Fresh Meal Replacement",
            "description": "Prepare a fresh replacement dish with chef quality verification and priority table/room delivery.",
            "estimated_resolution_time_minutes": 20,
            "estimated_cost_usd": 20.0,
            "guest_satisfaction_potential": 79,
            "recurrence_risk": 25,
            "operational_feasibility": 94,
            "approval_level": "F&B Supervisor",
        },
        {
            "key": "remake_and_waive",
            "title": "Fresh Replacement + Meal Charge Waiver",
            "description": "Replace the meal immediately and waive the item charge with personal F&B manager apology.",
            "estimated_resolution_time_minutes": 20,
            "estimated_cost_usd": 45.0,
            "guest_satisfaction_potential": 92,
            "recurrence_risk": 18,
            "operational_feasibility": 86,
            "approval_level": "F&B Manager",
        },
        {
            "key": "dining_voucher",
            "title": "Complimentary Next-Meal / Beverage Credit",
            "description": "Offer a manager-approved dining voucher for the guest's next meal in addition to immediate correction.",
            "estimated_resolution_time_minutes": 15,
            "estimated_cost_usd": 50.0,
            "guest_satisfaction_potential": 87,
            "recurrence_risk": 22,
            "operational_feasibility": 84,
            "approval_level": "Duty Manager",
        },
    ],
    "Room Service": [
        {
            "key": "express_runner",
            "title": "Express Runner Dispatch + Hot Replacement",
            "description": "Dispatch dedicated runner with freshly heated/prepared order and missing items immediately.",
            "estimated_resolution_time_minutes": 18,
            "estimated_cost_usd": 18.0,
            "guest_satisfaction_potential": 77,
            "recurrence_risk": 28,
            "operational_feasibility": 93,
            "approval_level": "Room Service Supervisor",
        },
        {
            "key": "fee_waiver_plus_comp",
            "title": "Waive Delivery Fee + Complimentary Dessert/Beverage",
            "description": "Expedite delivery, waive tray/delivery charge, and include a complimentary dessert with apology card.",
            "estimated_resolution_time_minutes": 20,
            "estimated_cost_usd": 38.0,
            "guest_satisfaction_potential": 90,
            "recurrence_risk": 20,
            "operational_feasibility": 89,
            "approval_level": "F&B Manager",
        },
        {
            "key": "full_meal_credit",
            "title": "Full Order Comp + Priority Kitchen Line",
            "description": "Comp the delayed in-room dining order and assign priority kitchen prep for future orders during stay.",
            "estimated_resolution_time_minutes": 18,
            "estimated_cost_usd": 65.0,
            "guest_satisfaction_potential": 93,
            "recurrence_risk": 16,
            "operational_feasibility": 76,
            "approval_level": "Duty Manager",
        },
    ],
    "Staff Behavior": [
        {
            "key": "manager_apology",
            "title": "Personal Duty Manager Apology & Follow-Up",
            "description": "Have the Duty Manager contact the guest promptly to acknowledge the concern and log staff coaching.",
            "estimated_resolution_time_minutes": 15,
            "estimated_cost_usd": 0.0,
            "guest_satisfaction_potential": 75,
            "recurrence_risk": 30,
            "operational_feasibility": 96,
            "approval_level": "Duty Manager",
        },
        {
            "key": "apology_plus_perk",
            "title": "Manager Apology + Late Checkout / Lounge Access",
            "description": "Deliver personal executive apology paired with complimentary late checkout or lounge access (subject to policy).",
            "estimated_resolution_time_minutes": 20,
            "estimated_cost_usd": 40.0,
            "guest_satisfaction_potential": 90,
            "recurrence_risk": 18,
            "operational_feasibility": 85,
            "approval_level": "Front Office Manager",
        },
        {
            "key": "reassign_attendant_and_comp",
            "title": "Dedicated Guest Liaison + Dining Credit",
            "description": "Assign a senior guest relations point of contact for the remainder of the stay and provide approved dining credit.",
            "estimated_resolution_time_minutes": 25,
            "estimated_cost_usd": 60.0,
            "guest_satisfaction_potential": 92,
            "recurrence_risk": 14,
            "operational_feasibility": 78,
            "approval_level": "General Manager / Duty Manager",
        },
    ],
    "Default": [
        {
            "key": "standard_fix",
            "title": "Targeted Department Resolution",
            "description": "Assign specialist staff to resolve the root issue directly and verify guest confirmation.",
            "estimated_resolution_time_minutes": 30,
            "estimated_cost_usd": 20.0,
            "guest_satisfaction_potential": 76,
            "recurrence_risk": 26,
            "operational_feasibility": 92,
            "approval_level": "Department Supervisor",
        },
        {
            "key": "expedited_plus_goodwill",
            "title": "Expedited Resolution + Approved Goodwill Credit",
            "description": "Fast-track departmental resolution and pair with a manager-approved F&B or stay credit.",
            "estimated_resolution_time_minutes": 25,
            "estimated_cost_usd": 45.0,
            "guest_satisfaction_potential": 89,
            "recurrence_risk": 18,
            "operational_feasibility": 84,
            "approval_level": "Duty Manager",
        },
        {
            "key": "room_change_or_upgrade",
            "title": "Room Relocation / Service Upgrade",
            "description": "Relocate or upgrade guest service experience immediately (subject to hotel availability).",
            "estimated_resolution_time_minutes": 20,
            "estimated_cost_usd": 70.0,
            "guest_satisfaction_potential": 91,
            "recurrence_risk": 12,
            "operational_feasibility": 70,
            "approval_level": "Front Office Manager",
        },
    ],
}


def _score_option(opt: Dict[str, Any], urgency: str, guest_tier: str) -> Dict[str, Any]:
    """Apply deterministic Python rule-based scoring to evaluate and compare recovery options."""
    tier_cfg = SAMPLE_RECOVERY_CONFIG["tier_multipliers"].get(
        guest_tier, SAMPLE_RECOVERY_CONFIG["tier_multipliers"]["Standard"]
    )
    weights = SAMPLE_RECOVERY_CONFIG["scoring_weights"]

    sat = min(100, int(opt["guest_satisfaction_potential"]) + tier_cfg["satisfaction_boost"])
    if urgency == "Critical":
        # High-touch options score higher under critical urgency
        sat = min(100, sat + (4 if opt["estimated_cost_usd"] >= 35 else -4))

    feasibility = int(opt["operational_feasibility"])
    recurrence_risk = int(opt["recurrence_risk"])
    low_risk_score = max(0, 100 - recurrence_risk)

    minutes = max(5, int(opt["estimated_resolution_time_minutes"]))
    speed_score = max(10.0, min(100.0, 100.0 - (minutes - 10) * 1.2))

    cost = round(float(opt["estimated_cost_usd"]) * tier_cfg["cost_multiplier"], 2)
    cost_efficiency = max(10.0, min(100.0, 100.0 - cost * 0.85))

    composite = (
        weights["guest_satisfaction"] * sat
        + weights["feasibility"] * feasibility
        + weights["low_recurrence_risk"] * low_risk_score
        + weights["speed"] * speed_score
        + weights["cost_efficiency"] * cost_efficiency
    )

    return {
        "option_id": opt["option_id"],
        "title": opt["title"],
        "description": opt["description"],
        "estimated_resolution_time_minutes": minutes,
        "estimated_resolution_time_label": f"~{minutes} mins (sample estimate)",
        "estimated_cost_usd": cost,
        "cost_label": f"~${cost:.2f} USD (sample estimate)",
        "is_sample_estimate": True,
        "guest_satisfaction_potential": sat,
        "guest_satisfaction_label": "High" if sat >= 85 else ("Medium" if sat >= 70 else "Moderate"),
        "recurrence_risk": recurrence_risk,
        "recurrence_risk_label": "Low" if recurrence_risk <= 20 else ("Medium" if recurrence_risk <= 35 else "High"),
        "operational_feasibility": feasibility,
        "operational_feasibility_label": "High" if feasibility >= 85 else ("Medium" if feasibility >= 70 else "Moderate"),
        "composite_score": round(composite, 2),
        "required_approval_level": opt.get("approval_level", "Duty Manager"),
    }


def _ai_tailor_options(
    description: str,
    category: str,
    urgency: str,
    options: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Use AI provider if available to tailor recovery option descriptions safely."""
    settings = get_settings()
    provider = settings.active_ai_provider()
    if provider == "fallback":
        return options

    prompt = (
        "You are a hotel service recovery advisor. Tailor the 'title' and 'description' of these "
        "3 recovery options for the guest complaint below. Do NOT invent specific dollar prices, "
        "room numbers, or unverified availability claims; keep estimates framed as options requiring "
        "management approval. Return JSON array with keys: option_id, title, description.\n\n"
        f"Category: {category} | Urgency: {urgency}\nComplaint: {description}\n"
        f"Options: {json.dumps([{'option_id': o['option_id'], 'title': o['title'], 'description': o['description']} for o in options])}"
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
            return options
        tailored = json.loads(match.group(0))
        by_id = {t.get("option_id"): t for t in tailored if isinstance(t, dict)}
        for opt in options:
            upd = by_id.get(opt["option_id"])
            if upd:
                if upd.get("title"):
                    opt["title"] = str(upd["title"]).strip()[:140]
                if upd.get("description"):
                    opt["description"] = str(upd["description"]).strip()[:350]
    except Exception as exc:
        logger.warning("AI recovery tailoring skipped (%s); using template options.", exc)
    return options


def simulate_recovery(
    payload: RecoverySimulateRequest,
    storage: Optional[StorageService] = None,
) -> Dict[str, Any]:
    """Generate, score, and persist service recovery options awaiting management approval."""
    store = storage or get_storage_service()

    complaint_record = None
    if payload.complaint_id:
        complaint_record = store.get_record_by_id(
            "complaints.json", payload.complaint_id, id_field="complaint_id"
        )
        if not complaint_record:
            raise KeyError(f"Complaint '{payload.complaint_id}' not found.")

    description = payload.complaint_description or (
        complaint_record.get("description") if complaint_record else None
    )
    if not description:
        raise ValueError("Provide either 'complaint_id' or 'complaint_description'.")

    room_number = payload.room_number or (
        complaint_record.get("room_number") if complaint_record else "Unspecified"
    )
    if payload.category and payload.urgency:
        category = payload.category
        urgency = payload.urgency
    elif complaint_record:
        category = payload.category or complaint_record.get("category", "Other")
        urgency = payload.urgency or complaint_record.get("urgency", "Medium")
    else:
        inferred = classify_with_rules(description, room_number=room_number)
        category = payload.category or inferred.category
        urgency = payload.urgency or inferred.urgency

    templates = _RECOVERY_TEMPLATES.get(category, _RECOVERY_TEMPLATES["Default"])
    raw_options = [
        {**tpl, "option_id": f"OPT-{idx}"}
        for idx, tpl in enumerate(templates, start=1)
    ]
    raw_options = _ai_tailor_options(description, category, urgency, raw_options)

    scored_options = [
        _score_option(opt, urgency=urgency, guest_tier=payload.guest_tier)
        for opt in raw_options
    ]
    scored_options.sort(key=lambda o: o["composite_score"], reverse=True)
    for rank, opt in enumerate(scored_options, start=1):
        opt["recommended_rank"] = rank

    existing_recoveries = store.get_all_records("recovery_actions.json")
    existing_ids = {r.get("recovery_id") for r in existing_recoveries if isinstance(r, dict)}
    recovery_id = generate_id("REC", existing_ids)
    now_iso = utc_now_iso()

    simulation_record = {
        "recovery_id": recovery_id,
        "complaint_id": payload.complaint_id,
        "room_number": room_number,
        "category": category,
        "urgency": urgency,
        "guest_tier": payload.guest_tier,
        "complaint_summary": description[:220],
        "recommended_option_id": scored_options[0]["option_id"],
        "options": scored_options,
        "requires_management_approval": True,
        "approval_status": "Pending Management Approval",
        "selected_option_id": None,
        "approved_by": None,
        "approved_at": None,
        "approval_notes": None,
        "estimate_disclaimer": SAMPLE_RECOVERY_CONFIG["estimate_disclaimer"],
        "scoring_weights": SAMPLE_RECOVERY_CONFIG["scoring_weights"],
        "created_at": now_iso,
    }

    store.add_record("recovery_actions.json", simulation_record, id_field="recovery_id")
    return simulation_record


def approve_recovery_action(
    payload: RecoveryApproveRequest,
    storage: Optional[StorageService] = None,
) -> Dict[str, Any]:
    """Finalize a recovery action after explicit management approval."""
    store = storage or get_storage_service()
    record = store.get_record_by_id(
        "recovery_actions.json", payload.recovery_id, id_field="recovery_id"
    )
    if not record:
        raise KeyError(f"Recovery simulation '{payload.recovery_id}' not found.")
    if record.get("approval_status") != "Pending Management Approval":
        raise ValueError("Only pending recovery simulations can be approved.")

    valid_option_ids = {opt.get("option_id") for opt in record.get("options", [])}
    if payload.selected_option_id not in valid_option_ids:
        raise ValueError(
            f"Option '{payload.selected_option_id}' is not part of recovery '{payload.recovery_id}'."
        )

    now_iso = utc_now_iso()
    updated = store.update_record(
        "recovery_actions.json",
        payload.recovery_id,
        {
            "approval_status": "Approved",
            "selected_option_id": payload.selected_option_id,
            "approved_by": payload.approved_by,
            "approved_at": now_iso,
            "approval_notes": payload.approval_notes,
        },
        id_field="recovery_id",
    )
    return updated or record


def reject_recovery_action(
    recovery_id: str,
    rejected_by: str,
    rejection_notes: Optional[str] = None,
    storage: Optional[StorageService] = None,
) -> Dict[str, Any]:
    """Reject a pending recovery simulation with an auditable manager decision."""
    store = storage or get_storage_service()
    record = store.get_record_by_id(
        "recovery_actions.json", recovery_id, id_field="recovery_id"
    )
    if not record:
        raise KeyError(f"Recovery simulation '{recovery_id}' not found.")
    if record.get("approval_status") != "Pending Management Approval":
        raise ValueError("Only pending recovery simulations can be rejected.")

    now_iso = utc_now_iso()
    updated = store.update_record(
        "recovery_actions.json",
        recovery_id,
        {
            "approval_status": "Rejected",
            "rejected_by": rejected_by,
            "rejected_at": now_iso,
            "rejection_notes": rejection_notes,
        },
        id_field="recovery_id",
    )
    return updated or record


def list_recovery_actions(
    complaint_id: Optional[str] = None,
    storage: Optional[StorageService] = None,
) -> List[Dict[str, Any]]:
    """List simulated and approved recovery plans."""
    store = storage or get_storage_service()
    records = store.get_all_records("recovery_actions.json")
    if complaint_id:
        records = [r for r in records if r.get("complaint_id") == complaint_id]
    records.sort(key=lambda r: r.get("created_at", ""), reverse=True)
    return records
