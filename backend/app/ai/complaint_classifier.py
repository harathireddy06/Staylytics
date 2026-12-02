"""AI complaint classification with Gemini/OpenAI support and rule-based fallback."""

from __future__ import annotations

import json
import logging
import re
from typing import Dict, List, Optional, Tuple

from pydantic import ValidationError

from app.config import get_settings
from app.schemas import (
    ALLOWED_CATEGORIES,
    ALLOWED_SENTIMENTS,
    ALLOWED_URGENCIES,
    AIClassificationResult,
)

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """You are a hotel guest complaint triage analyst.
Classify the guest complaint strictly into a valid JSON object with these exact keys:
- "category": one of ["Housekeeping", "Maintenance", "Food and Beverage", "Front Office", "Staff Behavior", "Room Service", "Security", "Other"]
- "subcategory": short specific issue label (2-6 words)
- "sentiment": one of ["Positive", "Neutral", "Negative", "Frustrated"]
- "urgency": one of ["Low", "Medium", "High", "Critical"]
- "summary": concise 1-sentence factual summary (max 160 chars)
- "confidence": float between 0.0 and 1.0
- "reasoning": brief 1-sentence explanation

Return ONLY raw JSON without markdown fences or extra commentary."""

_CATEGORY_RULES: List[Tuple[str, str, List[str]]] = [
    (
        "Maintenance",
        "HVAC / Air Conditioning",
        [
            "ac",
            "a/c",
            "air conditioner",
            "air conditioning",
            "cooling",
            "thermostat",
            "hvac",
            "warm air",
            "room temperature",
            "hot room",
            "vent",
            "heating",
            "heater",
        ],
    ),
    (
        "Maintenance",
        "Plumbing & Water Supply",
        [
            "shower",
            "water pressure",
            "hot water",
            "cold water",
            "sink",
            "drain",
            "clogged",
            "toilet",
            "flush",
            "pipe",
            "faucet",
            "tap",
            "leak",
            "leaking",
        ],
    ),
    (
        "Maintenance",
        "Electrical & Room Fixtures",
        [
            "light",
            "bulb",
            "lamp",
            "outlet",
            "socket",
            "power",
            "tv",
            "television",
            "remote",
            "curtain",
            "blind",
            "broken",
            "elevator",
            "lift",
        ],
    ),
    (
        "Housekeeping",
        "Linen & Room Cleanliness",
        [
            "dirty",
            "stain",
            "stains",
            "stained",
            "hair",
            "dust",
            "dusty",
            "bedsheet",
            "bed sheet",
            "sheets",
            "pillow",
            "pillowcase",
            "towel",
            "towels",
            "trash",
            "garbage",
            "smell",
            "odor",
            "musty",
            "clean",
            "housekeeping",
            "unclean",
            "mug",
            "soap residue",
            "skipped our room",
        ],
    ),
    (
        "Room Service",
        "In-Room Dining Delay & Accuracy",
        [
            "room service",
            "in-room dining",
            "tray",
            "cutlery",
            "delivered to room",
            "room delivery",
            "extension",
            "minutes late",
            "took over",
        ],
    ),
    (
        "Food and Beverage",
        "Dining Quality & Dietary Accuracy",
        [
            "breakfast",
            "buffet",
            "restaurant",
            "dinner",
            "lunch",
            "food",
            "coffee",
            "tea",
            "pasta",
            "soup",
            "eggs",
            "pancakes",
            "fruit",
            "stale",
            "inedible",
            "salty",
            "undercooked",
            "raw",
            "vegetarian",
            "vegan",
            "allergy",
            "meat",
            "burnt",
        ],
    ),
    (
        "Staff Behavior",
        "Staff Conduct & Professionalism",
        [
            "rude",
            "attitude",
            "unprofessional",
            "dismissive",
            "impolite",
            "arrogant",
            "sighed",
            "yelled",
            "shouted",
            "ignored",
            "entered our room",
            "without waiting",
            "without knocking",
            "privacy",
            "behavior",
            "conduct",
            "staff member",
        ],
    ),
    (
        "Security",
        "Access Control, Locks & Safety",
        [
            "keycard",
            "key card",
            "locked out",
            "door lock",
            "latch",
            "deadbolt",
            "safety",
            "security",
            "theft",
            "stolen",
            "missing item",
            "noise",
            "shouting",
            "banging",
            "corridor",
            "midnight",
            "safe box",
        ],
    ),
    (
        "Front Office",
        "Check-in, Billing & Reception",
        [
            "check-in",
            "check in",
            "checkout",
            "check-out",
            "billing",
            "invoice",
            "folio",
            "charge",
            "charges",
            "minibar",
            "pre-authorization",
            "double charged",
            "reception",
            "front desk",
            "reservation",
            "booking",
        ],
    ),
]

_CRITICAL_KEYWORDS = {
    "allergy",
    "allergic",
    "meat in vegetarian",
    "vegetarian",
    "flooding",
    "flood",
    "fire",
    "smoke",
    "spark",
    "stolen",
    "theft",
    "unsafe",
    "safety concern",
    "door latch does not lock",
    "does not lock",
    "entered our room without",
    "stopped working completely",
    "medical",
    "injury",
}

_HIGH_KEYWORDS = {
    "not cooling",
    "not working",
    "warm air",
    "too high",
    "no hot water",
    "leaking",
    "leak",
    "stained",
    "stains",
    "hair",
    "dirty",
    "rude",
    "dismissive",
    "unprofessional",
    "locked out",
    "keycard",
    "65 minutes",
    "55 minutes",
    "hour",
    "cannot sleep",
    "unbearable",
    "worst",
    "disgusting",
    "inedible",
}

_FRUSTRATED_KEYWORDS = {
    "frustrated",
    "unacceptable",
    "ridiculous",
    "cannot sleep",
    "inedible",
    "rude",
    "dismissive",
    "locked out",
    "stopped working",
    "again",
    "twice",
    "over an hour",
    "nearly an hour",
    "completely",
    "still",
    "!",
}


def _extract_json_object(raw_text: str) -> Dict[str, object]:
    """Extract and parse a JSON object from LLM text output."""
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1)
    else:
        brace_match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if brace_match:
            cleaned = brace_match.group(0)
    return json.loads(cleaned)


def _normalize_classification(
    payload: Dict[str, object], source: str
) -> AIClassificationResult:
    """Validate and coerce LLM JSON output into strict backend schemas."""
    category = str(payload.get("category", "Other")).strip()
    if category not in ALLOWED_CATEGORIES:
        category = "Other"

    urgency = str(payload.get("urgency", "Medium")).strip().title()
    if urgency not in ALLOWED_URGENCIES:
        urgency = "Medium"

    sentiment = str(payload.get("sentiment", "Negative")).strip().title()
    if sentiment not in ALLOWED_SENTIMENTS:
        sentiment = "Negative"

    subcategory = str(payload.get("subcategory", f"{category} Issue")).strip()[:120]
    if len(subcategory) < 2:
        subcategory = f"{category} Issue"

    summary = str(payload.get("summary", "")).strip()[:300]
    if len(summary) < 3:
        summary = f"Guest reported a {category.lower()} issue."

    try:
        confidence = float(payload.get("confidence", 0.85))
    except (TypeError, ValueError):
        confidence = 0.85
    confidence = max(0.0, min(1.0, confidence))

    reasoning = payload.get("reasoning")
    reasoning_str = str(reasoning).strip()[:300] if reasoning else None

    return AIClassificationResult(
        category=category,  # type: ignore[arg-type]
        subcategory=subcategory,
        sentiment=sentiment,  # type: ignore[arg-type]
        urgency=urgency,  # type: ignore[arg-type]
        summary=summary,
        confidence=round(confidence, 2),
        source=source,  # type: ignore[arg-type]
        reasoning=reasoning_str,
    )


def classify_with_rules(
    description: str, room_number: Optional[str] = None
) -> AIClassificationResult:
    """Deterministic rule-based complaint classifier fallback."""
    text = (description or "").strip()
    lower = text.lower()

    best_category = "Other"
    best_subcategory = "General Guest Concern"
    best_score = 0

    for category, subcategory, keywords in _CATEGORY_RULES:
        score = 0
        for kw in keywords:
            if kw in lower:
                # Longer phrases get higher specificity weight
                score += 2 if " " in kw else 1
        if score > best_score:
            best_score = score
            best_category = category
            best_subcategory = subcategory

    # Special disambiguation: "room service" + food words stays Room Service
    if "room service" in lower or "in-room dining" in lower:
        best_category = "Room Service"
        best_subcategory = "In-Room Dining Delay & Accuracy"

    # Special disambiguation: explicit staff misconduct at any desk/area -> Staff Behavior
    if any(
        w in lower
        for w in ("rude", "dismissive", "unprofessional", "impolite", "arrogant", "yelled", "without knocking", "without waiting")
    ):
        best_category = "Staff Behavior"
        best_subcategory = "Staff Conduct & Professionalism"
        best_score = max(best_score, 3)

    # Determine urgency
    urgency = "Medium"
    if any(kw in lower for kw in _CRITICAL_KEYWORDS):
        urgency = "Critical"
    elif any(kw in lower for kw in _HIGH_KEYWORDS):
        urgency = "High"
    elif any(w in lower for w in ("minor", "small", "suggestion", "feedback", "thank")):
        urgency = "Low"

    # Determine sentiment
    if any(w in lower for w in ("thank", "great", "helpful", "appreciate")) and best_score == 0:
        sentiment = "Positive"
    elif any(kw in lower for kw in _FRUSTRATED_KEYWORDS) or urgency == "Critical":
        sentiment = "Frustrated"
    elif best_score > 0 or any(
        w in lower for w in ("not", "broken", "cold", "late", "dirty", "wrong", "bad", "issue", "problem")
    ):
        sentiment = "Negative"
    else:
        sentiment = "Neutral"

    clean_summary = re.sub(r"\s+", " ", text).strip()
    if len(clean_summary) > 140:
        clean_summary = clean_summary[:137].rstrip() + "..."
    if room_number and room_number.lower() not in clean_summary.lower():
        summary = f"Room {room_number}: {clean_summary}"
    else:
        summary = clean_summary
    summary = summary[:300]

    confidence = min(0.92, 0.65 + 0.06 * best_score)

    return AIClassificationResult(
        category=best_category,  # type: ignore[arg-type]
        subcategory=best_subcategory,
        sentiment=sentiment,  # type: ignore[arg-type]
        urgency=urgency,  # type: ignore[arg-type]
        summary=summary,
        confidence=round(confidence, 2),
        source="rule_based_fallback",
        reasoning=f"Matched rule-based indicators for {best_category} ({best_subcategory}).",
    )


def _classify_with_gemini(description: str, room_number: str) -> AIClassificationResult:
    """Call Google Gemini API using google-genai SDK."""
    from google import genai  # local import so optional dependency failures fall back safely

    settings = get_settings()
    client = genai.Client(api_key=settings.GEMINI_API_KEY)
    prompt = f"{_SYSTEM_PROMPT}\n\nRoom: {room_number}\nComplaint: {description}"
    response = client.models.generate_content(
        model=settings.GEMINI_MODEL,
        contents=prompt,
    )
    raw_text = getattr(response, "text", "") or ""
    parsed = _extract_json_object(raw_text)
    return _normalize_classification(parsed, source="gemini")


def _classify_with_openai(description: str, room_number: str) -> AIClassificationResult:
    """Call OpenAI API using official openai SDK."""
    from openai import OpenAI

    settings = get_settings()
    client = OpenAI(api_key=settings.OPENAI_API_KEY, timeout=15.0)
    response = client.chat.completions.create(
        model=settings.OPENAI_MODEL,
        temperature=0.1,
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": f"Room: {room_number}\nComplaint: {description}"},
        ],
    )
    raw_text = response.choices[0].message.content or ""
    parsed = _extract_json_object(raw_text)
    return _normalize_classification(parsed, source="openai")


def classify_complaint(
    description: str, room_number: str = "Unknown"
) -> AIClassificationResult:
    """Classify a guest complaint via LLM API or local trained ML models with rule fallback."""
    from app.ai.ml_predictor import predict_with_local_ml

    settings = get_settings()
    provider = settings.active_ai_provider()

    if provider == "gemini":
        try:
            return _classify_with_gemini(description, room_number)
        except (ValidationError, json.JSONDecodeError, Exception) as exc:
            logger.warning("Gemini classification failed (%s); trying local ML models.", exc)
    elif provider == "openai":
        try:
            return _classify_with_openai(description, room_number)
        except (ValidationError, json.JSONDecodeError, Exception) as exc:
            logger.warning("OpenAI classification failed (%s); trying local ML models.", exc)

    if provider != "fallback":
        ml_result = predict_with_local_ml(description, room_number=room_number)
        if ml_result is not None:
            return ml_result

    return classify_with_rules(description, room_number=room_number)
