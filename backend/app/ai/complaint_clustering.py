"""Complaint DNA clustering and hidden pattern detection."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any, Dict, List, Optional

import numpy as np
from sklearn.cluster import DBSCAN

from app.ai.complaint_embeddings import compute_similarity_matrix, get_complaint_embeddings
from app.config import get_settings
from app.storage.storage_service import StorageService, get_storage_service
from app.utils.helpers import extract_floor_from_room, parse_iso_datetime, utc_now_iso

_STOPWORDS = {
    "the", "and", "for", "was", "were", "with", "that", "this", "from", "have",
    "has", "had", "our", "room", "not", "very", "too", "but", "when", "they",
    "there", "into", "after", "even", "still", "been", "being", "about", "are",
    "all", "out", "over", "also", "just", "did", "does", "feels", "felt",
}


def _extract_keywords(descriptions: List[str], top_n: int = 5) -> List[str]:
    counts: Counter[str] = Counter()
    for desc in descriptions:
        words = re.findall(r"[a-zA-Z]{3,}", desc.lower())
        for w in words:
            if w not in _STOPWORDS:
                counts[w] += 1
    return [word for word, _ in counts.most_common(top_n)]


def _compute_time_window(cluster_complaints: List[Dict[str, Any]]) -> Dict[str, Any]:
    timestamps = []
    for c in cluster_complaints:
        ts = c.get("created_at")
        if ts:
            try:
                timestamps.append(parse_iso_datetime(ts))
            except Exception:
                continue
    if not timestamps:
        return {"first_seen": None, "last_seen": None, "span_hours": 0.0, "recent_burst": False}

    timestamps.sort()
    first_dt, last_dt = timestamps[0], timestamps[-1]
    span_hours = round((last_dt - first_dt).total_seconds() / 3600.0, 2)
    recent_burst = len(timestamps) >= 3 and span_hours <= 168.0
    return {
        "first_seen": first_dt.isoformat().replace("+00:00", "Z"),
        "last_seen": last_dt.isoformat().replace("+00:00", "Z"),
        "span_hours": span_hours,
        "recent_burst": recent_burst,
    }


def _build_dna_profile(
    cluster_idx: int,
    member_indices: List[int],
    ordered_complaints: List[Dict[str, Any]],
    sim_matrix: np.ndarray,
) -> Dict[str, Any]:
    members = [ordered_complaints[i] for i in member_indices]
    categories = Counter(c.get("category", "Other") for c in members)
    subcategories = Counter(c.get("subcategory", "General") for c in members)
    departments = Counter(c.get("department", "Guest Relations Department") for c in members)
    floors = Counter(
        c.get("floor") or extract_floor_from_room(c.get("room_number", "")) for c in members
    )
    urgencies = Counter(c.get("urgency", "Medium") for c in members)

    primary_category = categories.most_common(1)[0][0]
    primary_subcategory = subcategories.most_common(1)[0][0]
    primary_department = departments.most_common(1)[0][0]
    dominant_floor, dominant_floor_count = floors.most_common(1)[0]

    # Average pairwise cosine similarity inside cluster
    pair_sims: List[float] = []
    for a_pos in range(len(member_indices)):
        for b_pos in range(a_pos + 1, len(member_indices)):
            pair_sims.append(float(sim_matrix[member_indices[a_pos], member_indices[b_pos]]))
    avg_similarity = round(sum(pair_sims) / len(pair_sims), 4) if pair_sims else 1.0

    descriptions = [c.get("description", "") for c in members]
    keywords = _extract_keywords(descriptions, top_n=5)
    time_window = _compute_time_window(members)

    # Recurrence score combines volume, similarity cohesion, and urgent count
    high_urgent_count = sum(1 for c in members if c.get("urgency") in ("High", "Critical"))
    recurrence_score = min(
        1.0,
        round(
            0.35 * min(len(members) / 5.0, 1.0)
            + 0.40 * avg_similarity
            + 0.25 * (high_urgent_count / len(members)),
            3,
        ),
    )

    if high_urgent_count >= 2 or urgencies.get("Critical", 0) >= 1:
        severity = "High"
    elif len(members) >= 4:
        severity = "High"
    else:
        severity = "Medium"

    floor_concentration = round(dominant_floor_count / len(members), 2)
    location_hint = (
        f"{dominant_floor} ({dominant_floor_count}/{len(members)} cases)"
        if floor_concentration >= 0.5
        else "Multiple Floors"
    )

    pattern_title = f"{primary_category}: {primary_subcategory}"
    if floor_concentration >= 0.6 and dominant_floor != "Common Area":
        pattern_title = f"{dominant_floor} - {pattern_title}"

    dna_id = f"DNA-{cluster_idx:03d}"
    return {
        "dna_id": dna_id,
        "pattern_title": pattern_title,
        "dna_signature": {
            "primary_category": primary_category,
            "primary_subcategory": primary_subcategory,
            "primary_department": primary_department,
            "keywords": keywords,
            "location_concentration": location_hint,
        },
        "complaint_ids": [c["complaint_id"] for c in members],
        "complaint_count": len(members),
        "avg_internal_similarity": avg_similarity,
        "recurrence_score": recurrence_score,
        "severity_level": severity,
        "affected_rooms": sorted({str(c.get("room_number", "")) for c in members if c.get("room_number")}),
        "affected_floors": dict(floors),
        "departments": dict(departments),
        "categories": dict(categories),
        "urgency_breakdown": dict(urgencies),
        "time_window": time_window,
        "sample_descriptions": descriptions[:3],
    }


def analyze_complaint_dna(
    storage: Optional[StorageService] = None,
    eps: Optional[float] = None,
    min_samples: Optional[int] = None,
    include_sample: bool = True,
) -> Dict[str, Any]:
    """Run semantic embedding + DBSCAN clustering and persist detected DNA patterns."""
    store = storage or get_storage_service()
    settings = get_settings()

    complaints = store.get_all_records("complaints.json")
    if not include_sample:
        complaints = [c for c in complaints if not c.get("is_sample_data", False)]

    if not complaints:
        empty_result = {
            "generated_at": utc_now_iso(),
            "embedding_model": settings.EMBEDDING_MODEL,
            "total_complaints_analyzed": 0,
            "cluster_count": 0,
            "recurring_complaint_count": 0,
            "clusters": [],
            "similarity_pairs": [],
            "department_patterns": {},
            "floor_patterns": {},
            "category_patterns": {},
        }
        existing = store.read_json("complaint_patterns.json")
        cache = existing.get("embedding_cache", {}) if isinstance(existing, dict) else {}
        store.write_json("complaint_patterns.json", {**empty_result, "embedding_cache": cache})
        return empty_result

    embeddings, ordered, model_used = get_complaint_embeddings(complaints, storage=store)
    sim_matrix = compute_similarity_matrix(embeddings)

    # Cosine distance matrix for DBSCAN: distance = 1 - cosine_similarity
    dist_matrix = np.clip(1.0 - sim_matrix, 0.0, 2.0)
    dbscan_eps = eps if eps is not None else settings.DBSCAN_EPS
    dbscan_min = min_samples if min_samples is not None else settings.DBSCAN_MIN_SAMPLES

    labels = DBSCAN(eps=dbscan_eps, min_samples=dbscan_min, metric="precomputed").fit_predict(
        dist_matrix
    )

    cluster_groups: Dict[int, List[int]] = {}
    for idx, label in enumerate(labels):
        if label != -1:
            cluster_groups.setdefault(int(label), []).append(idx)

    # Secondary category+subcategory grouping for any unclustered items that share exact subcategory >= 2
    unclustered = [idx for idx, label in enumerate(labels) if label == -1]
    subcat_buckets: Dict[Tuple[str, str], List[int]] = {}
    for idx in unclustered:
        comp = ordered[idx]
        key = (comp.get("category", "Other"), comp.get("subcategory", "General"))
        subcat_buckets.setdefault(key, []).append(idx)

    next_label = (max(cluster_groups.keys()) + 1) if cluster_groups else 0
    for key, idxs in subcat_buckets.items():
        if len(idxs) >= 2:
            cluster_groups[next_label] = idxs
            next_label += 1

    clusters: List[Dict[str, Any]] = []
    for cluster_num, (_, member_indices) in enumerate(
        sorted(cluster_groups.items(), key=lambda kv: len(kv[1]), reverse=True), start=1
    ):
        clusters.append(_build_dna_profile(cluster_num, member_indices, ordered, sim_matrix))

    # Top semantic similarity pairs above threshold
    threshold = settings.SIMILARITY_THRESHOLD
    similarity_pairs: List[Dict[str, Any]] = []
    n = len(ordered)
    for i in range(n):
        for j in range(i + 1, n):
            score = float(sim_matrix[i, j])
            if score >= threshold:
                similarity_pairs.append(
                    {
                        "complaint_a": ordered[i]["complaint_id"],
                        "complaint_b": ordered[j]["complaint_id"],
                        "room_a": ordered[i].get("room_number"),
                        "room_b": ordered[j].get("room_number"),
                        "category_a": ordered[i].get("category"),
                        "category_b": ordered[j].get("category"),
                        "similarity_score": round(score, 4),
                    }
                )
    similarity_pairs.sort(key=lambda item: item["similarity_score"], reverse=True)

    # Aggregate patterns by department, floor, and category
    dept_counts = Counter(c.get("department", "Unknown") for c in ordered)
    floor_counts = Counter(
        c.get("floor") or extract_floor_from_room(c.get("room_number", "")) for c in ordered
    )
    cat_counts = Counter(c.get("category", "Other") for c in ordered)

    recurring_ids = {cid for cl in clusters for cid in cl["complaint_ids"]}

    result = {
        "generated_at": utc_now_iso(),
        "embedding_model": model_used,
        "total_complaints_analyzed": len(ordered),
        "cluster_count": len(clusters),
        "recurring_complaint_count": len(recurring_ids),
        "clusters": clusters,
        "similarity_pairs": similarity_pairs[:30],
        "department_patterns": dict(dept_counts.most_common()),
        "floor_patterns": dict(floor_counts.most_common()),
        "category_patterns": dict(cat_counts.most_common()),
    }

    existing = store.read_json("complaint_patterns.json")
    cache = existing.get("embedding_cache", {}) if isinstance(existing, dict) else {}
    store.write_json("complaint_patterns.json", {**result, "embedding_cache": cache})
    return result
