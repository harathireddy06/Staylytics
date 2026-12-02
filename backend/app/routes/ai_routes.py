"""API routes for inspecting trained ML model accuracy metrics and retraining."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.ai.ml_predictor import get_training_metrics, reload_models
from app.ai.train_models import train_all_models
from app.schemas import UserPublic
from app.services.auth_service import require_roles
from app.storage.storage_service import get_storage_service

router = APIRouter(prefix="/ai", tags=["ML Models & Metrics"])


@router.get("/metrics", summary="Get trained ML model accuracy & evaluation scores (Staff/Manager)")
def read_ml_metrics(_staff: UserPublic = Depends(require_roles("staff", "manager"))):
    """Return train/test split accuracy, F1, CV, MAE, R², ROC-AUC, and DBSCAN metrics."""
    metrics = get_training_metrics()
    if not metrics:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Trained model metrics not found. Run POST /ai/retrain first.",
        )
    return metrics


@router.post("/retrain", summary="Retrain local ML models on dataset + stored complaints (Manager only)")
def trigger_retrain(
    include_stored_complaints: bool = True,
    _manager: UserPublic = Depends(require_roles("manager")),
):
    """Re-run the 80/20 training & evaluation pipeline and reload in-memory model cache."""
    extra = None
    if include_stored_complaints:
        store = get_storage_service()
        extra = [
            c
            for c in store.get_all_records("complaints.json")
            if not c.get("is_sample_data", False)
        ]
    summary = train_all_models(extra_records=extra)
    reload_models()
    return {
        "message": "Local ML models retrained and reloaded successfully.",
        "summary": summary,
    }
