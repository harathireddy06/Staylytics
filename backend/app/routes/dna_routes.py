"""Complaint DNA semantic clustering and similarity routes."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.ai.complaint_clustering import analyze_complaint_dna
from app.ai.complaint_embeddings import find_similar_complaints
from app.schemas import UserPublic
from app.services.auth_service import require_roles
from app.services.complaint_service import complaint_matches_department
from app.storage.storage_service import StorageError, get_storage_service

router = APIRouter(prefix="/dna", tags=["Complaint DNA"])


@router.get("/patterns", summary="Detect hidden Complaint DNA patterns and clusters (Staff/Manager)")
def get_complaint_dna_patterns(
    refresh: bool = Query(default=True, description="Re-run clustering against latest complaints"),
    eps: Optional[float] = Query(default=None, ge=0.05, le=1.5),
    min_samples: Optional[int] = Query(default=None, ge=2, le=10),
    include_sample: bool = Query(default=True),
    _manager: UserPublic = Depends(require_roles("manager")),
):
    """Cluster complaints semantically using Sentence Transformers + DBSCAN and return DNA profiles."""
    try:
        store = get_storage_service()
        if not refresh:
            cached = store.read_json("complaint_patterns.json")
            if isinstance(cached, dict) and cached.get("generated_at"):
                return {k: v for k, v in cached.items() if k != "embedding_cache"}

        return analyze_complaint_dna(
            storage=store,
            eps=eps,
            min_samples=min_samples,
            include_sample=include_sample,
        )
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.get("/similar/{complaint_id}", summary="Find semantically similar complaints (Staff/Manager)")
def get_similar_complaints(
    complaint_id: str,
    threshold: Optional[float] = Query(default=None, ge=0.1, le=1.0),
    top_k: int = Query(default=5, ge=1, le=20),
    current_user: UserPublic = Depends(require_roles("staff", "manager")),
):
    """Find complaints with similar meaning to the target complaint via cosine similarity."""
    try:
        store = get_storage_service()
        target = store.get_record_by_id("complaints.json", complaint_id, id_field="complaint_id")
        if not target:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Complaint '{complaint_id}' was not found.",
            )
        all_complaints = store.get_all_records("complaints.json")
        if current_user.role == "staff":
            if not complaint_matches_department(target, current_user.department):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You do not have permission to access this complaint.",
                )
            all_complaints = [
                complaint
                for complaint in all_complaints
                if complaint_matches_department(complaint, current_user.department)
            ]
        similar = find_similar_complaints(
            target_complaint_id=complaint_id,
            complaints=all_complaints,
            threshold=threshold,
            top_k=top_k,
            storage=store,
        )
        return {
            "complaint_id": complaint_id,
            "room_number": target.get("room_number"),
            "description": target.get("description"),
            "similar_count": len(similar),
            "similar_complaints": similar,
        }
    except HTTPException:
        raise
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))
