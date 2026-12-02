"""Complaint-specific root-cause and recommendation APIs."""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

from fastapi import APIRouter, Depends, HTTPException, status

from app.ai.complaint_embeddings import find_similar_complaints
from app.ai.complaint_intelligence import (
    AIAnalysisUnavailableError,
    AIResponseError,
    analyze_complaint_root_cause,
    generate_complaint_recommendations,
)
from app.schemas import (
    ComplaintRecommendationSet,
    ComplaintRootCauseAnalysis,
    UserPublic,
)
from app.services.auth_service import require_roles
from app.services.complaint_service import (
    ComplaintAccessDeniedError,
    ComplaintNotFoundError,
    complaint_matches_department,
    get_complaint,
)
from app.storage.storage_service import StorageError, get_storage_service

router = APIRouter(tags=["Complaint-specific AI"])


def _get_complaint_context(
    complaint_id: str,
    current_user: UserPublic,
) -> Tuple[
    Dict[str, Any],
    List[Dict[str, Any]],
    List[Dict[str, Any]],
    List[Dict[str, Any]],
]:
    department_filter = (
        (current_user.department or "") if current_user.role == "staff" else None
    )
    complaint = get_complaint(
        complaint_id,
        department_filter=department_filter,
    )
    store = get_storage_service()
    all_complaints = store.get_all_records("complaints.json")
    if current_user.role == "staff":
        all_complaints = [
            item
            for item in all_complaints
            if complaint_matches_department(item, current_user.department)
        ]

    similar_matches = find_similar_complaints(
        target_complaint_id=complaint_id,
        complaints=all_complaints,
        top_k=5,
        storage=store,
    )
    similarity_by_id = {
        item["complaint_id"]: item.get("similarity_score")
        for item in similar_matches
    }
    accessible_ids = {
        item["complaint_id"] for item in all_complaints if item.get("complaint_id")
    }
    relevant_ids = {complaint_id, *similarity_by_id}
    patterns_data = store.read_json("complaint_patterns.json")
    complaint_patterns: List[Dict[str, Any]] = []
    if isinstance(patterns_data, dict):
        clusters = patterns_data.get("clusters", [])
        if not isinstance(clusters, list):
            clusters = []
        for cluster in clusters:
            if not isinstance(cluster, dict):
                continue
            raw_cluster_ids = cluster.get("complaint_ids", [])
            if not isinstance(raw_cluster_ids, list):
                continue
            cluster_ids = [
                item
                for item in raw_cluster_ids
                if item in accessible_ids
            ]
            if current_user.role == "staff" and len(cluster_ids) != len(raw_cluster_ids):
                continue
            if not (set(cluster_ids) & relevant_ids):
                continue
            relevant_ids.update(cluster_ids)
            signature = cluster.get("dna_signature", {})
            if not isinstance(signature, dict):
                signature = {}
            keywords = signature.get("keywords", [])
            if not isinstance(keywords, list):
                keywords = []
            complaint_patterns.append(
                {
                    "pattern_title": cluster.get("pattern_title"),
                    "complaint_count": len(cluster_ids),
                    "complaint_ids": cluster_ids,
                    "primary_category": signature.get("primary_category"),
                    "keywords": keywords[:5],
                }
            )
    similar_complaints = [
        {
            **item,
            "similarity_score": similarity_by_id.get(item["complaint_id"]),
        }
        for item in all_complaints
        if item.get("complaint_id") in relevant_ids
        and item.get("complaint_id") != complaint_id
    ]
    similar_ids = {item["complaint_id"] for item in similar_complaints}
    prior_recoveries = [
        item
        for item in store.get_all_records("recovery_actions.json")
        if item.get("complaint_id") in similar_ids
    ]
    return complaint, similar_complaints, prior_recoveries, complaint_patterns


def _raise_analysis_error(exc: Exception) -> None:
    if isinstance(exc, ComplaintNotFoundError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    if isinstance(exc, ComplaintAccessDeniedError):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    if isinstance(exc, AIAnalysisUnavailableError):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    if isinstance(exc, AIResponseError):
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    if isinstance(exc, StorageError):
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc
    raise exc


@router.get(
    "/complaints/{complaint_id}/root-cause",
    response_model=ComplaintRootCauseAnalysis,
    summary="Generate an evidence-linked root-cause analysis for one complaint",
)
def get_complaint_root_cause(
    complaint_id: str,
    current_user: UserPublic = Depends(require_roles("staff", "manager")),
):
    """Generate an AI hypothesis from the complaint and authorized history."""
    try:
        complaint, similar, recoveries, patterns = _get_complaint_context(
            complaint_id, current_user
        )
        return analyze_complaint_root_cause(
            complaint, similar, recoveries, patterns
        )
    except (
        AIAnalysisUnavailableError,
        AIResponseError,
        ComplaintAccessDeniedError,
        ComplaintNotFoundError,
        StorageError,
    ) as exc:
        _raise_analysis_error(exc)


@router.get(
    "/complaints/{complaint_id}/recommendations",
    response_model=ComplaintRecommendationSet,
    summary="Generate complaint-specific service recommendations",
)
def get_complaint_recommendations(
    complaint_id: str,
    current_user: UserPublic = Depends(require_roles("staff", "manager")),
):
    """Generate and validate actionable recommendations for one complaint."""
    try:
        complaint, similar, recoveries, patterns = _get_complaint_context(
            complaint_id, current_user
        )
        return generate_complaint_recommendations(
            complaint, similar, recoveries, patterns
        )
    except (
        AIAnalysisUnavailableError,
        AIResponseError,
        ComplaintAccessDeniedError,
        ComplaintNotFoundError,
        StorageError,
    ) as exc:
        _raise_analysis_error(exc)
