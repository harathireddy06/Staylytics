"""Local trained ML model loader and inference engine."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, Optional

import joblib
import numpy as np

from app.ai.complaint_embeddings import encode_texts
from app.config import APP_DIR
from app.schemas import ALLOWED_CATEGORIES, ALLOWED_SENTIMENTS, ALLOWED_URGENCIES, AIClassificationResult

logger = logging.getLogger(__name__)

MODELS_DIR: Path = APP_DIR / "ai" / "models"
METRICS_FILE: Path = MODELS_DIR / "training_metrics.json"

_CACHE: Dict[str, Any] = {}


def reload_models() -> None:
    """Clear in-memory model cache after retraining."""
    _CACHE.clear()


def _load_artifact(filename: str) -> Optional[Any]:
    if filename in _CACHE:
        return _CACHE[filename]
    path = MODELS_DIR / filename
    if not path.exists():
        return None
    try:
        artifact = joblib.load(path)
        _CACHE[filename] = artifact
        return artifact
    except Exception as exc:
        logger.warning("Failed to load ML artifact '%s': %s", filename, exc)
        return None


def models_available() -> bool:
    """Return True if core trained classification models are present on disk."""
    required = (
        "category_model.joblib",
        "subcategory_model.joblib",
        "urgency_model.joblib",
        "sentiment_model.joblib",
    )
    return all((MODELS_DIR / name).exists() for name in required)


def _predict_with_confidence(model: Any, features: np.ndarray) -> tuple[str, float]:
    pred = str(model.predict(features)[0])
    conf = 0.8
    if hasattr(model, "predict_proba"):
        probs = model.predict_proba(features)[0]
        conf = float(np.max(probs))
    return pred, round(conf, 3)


def predict_with_local_ml(
    description: str,
    room_number: Optional[str] = None,
) -> Optional[AIClassificationResult]:
    """Classify complaint category, subcategory, urgency, and sentiment using trained local models."""
    cat_model = _load_artifact("category_model.joblib")
    subcat_model = _load_artifact("subcategory_model.joblib")
    urg_bundle = _load_artifact("urgency_model.joblib")
    sent_bundle = _load_artifact("sentiment_model.joblib")

    if not all([cat_model, subcat_model, urg_bundle, sent_bundle]):
        return None

    try:
        vectors, emb_model_used = encode_texts([description.strip()])
        emb = np.array(vectors, dtype=np.float32)

        category, cat_conf = _predict_with_confidence(cat_model, emb)
        if category not in ALLOWED_CATEGORIES:
            category = "Other"

        subcategory, _ = _predict_with_confidence(subcat_model, emb)

        urg_tfidf = urg_bundle["tfidf"].transform([description.strip()]).toarray().astype(np.float32)
        urg_features = np.hstack([emb, urg_tfidf])
        urgency, urg_conf = _predict_with_confidence(urg_bundle["model"], urg_features)
        if urgency not in ALLOWED_URGENCIES:
            urgency = "Medium"

        sent_tfidf = sent_bundle["tfidf"].transform([description.strip()]).toarray().astype(np.float32)
        sent_features = np.hstack([emb, sent_tfidf])
        sentiment, sent_conf = _predict_with_confidence(sent_bundle["model"], sent_features)
        if sentiment not in ALLOWED_SENTIMENTS:
            sentiment = "Negative"

        clean_summary = re.sub(r"\s+", " ", description.strip())
        if len(clean_summary) > 140:
            clean_summary = clean_summary[:137].rstrip() + "..."
        if room_number and room_number.lower() not in clean_summary.lower():
            summary = f"Room {room_number}: {clean_summary}"
        else:
            summary = clean_summary

        avg_conf = round((cat_conf + urg_conf + sent_conf) / 3.0, 2)
        return AIClassificationResult(
            category=category,  # type: ignore[arg-type]
            subcategory=subcategory,
            sentiment=sentiment,  # type: ignore[arg-type]
            urgency=urgency,  # type: ignore[arg-type]
            summary=summary[:300],
            confidence=avg_conf,
            source="local_ml_model",
            reasoning=(
                f"Predicted by local trained ML models ({emb_model_used} + scikit-learn) "
                f"[cat_conf={cat_conf:.2f}, urg_conf={urg_conf:.2f}, sent_conf={sent_conf:.2f}]."
            ),
        )
    except Exception as exc:
        logger.warning("Local ML prediction failed (%s); falling back.", exc)
        return None


def predict_operations_risk(
    description: str,
    category: str,
    urgency: str,
    department: str,
    room_number: str,
    sla_hours: int,
) -> Optional[Dict[str, Any]]:
    """Predict expected resolution hours and SLA breach probability using trained Random Forests."""
    bundle = _load_artifact("operations_models.joblib")
    if not isinstance(bundle, dict):
        return None

    try:
        vectors, _ = encode_texts([description.strip()])
        emb = np.array(vectors, dtype=np.float32)
        emb_reduced = bundle["svd"].transform(emb)

        m = re.search(r"(\d+)", str(room_number or ""))
        floor_num = 1
        if m and len(m.group(1)) > 2:
            floor_num = int(m.group(1)[:-2])

        word_count = len(description.split())
        cat_vals = np.array([[category, urgency, department]], dtype=object)
        num_vals = np.array([[floor_num, float(sla_hours), float(word_count)]], dtype=np.float32)
        X = np.hstack([cat_vals, num_vals, emb_reduced])

        pred_hours = float(bundle["regressor"].predict(X)[0])
        breach_prob = float(bundle["classifier"].predict_proba(X)[0][1])

        return {
            "predicted_resolution_hours": round(max(0.1, pred_hours), 2),
            "sla_breach_probability": round(breach_prob, 3),
            "predicted_sla_breach": breach_prob >= 0.5,
            "model_source": "RandomForest (local trained)",
        }
    except Exception as exc:
        logger.warning("Operations ML prediction skipped (%s).", exc)
        return None


def get_training_metrics() -> Optional[Dict[str, Any]]:
    """Load saved evaluation metrics JSON from the latest training run."""
    if not METRICS_FILE.exists():
        return None
    try:
        return json.loads(METRICS_FILE.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Could not read training metrics (%s).", exc)
        return None
