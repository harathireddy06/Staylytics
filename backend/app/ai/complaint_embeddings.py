"""Semantic embeddings and cosine similarity engine using all-MiniLM-L6-v2 with local caching."""

from __future__ import annotations

import hashlib
import logging
import math
import re
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from sklearn.metrics.pairwise import cosine_similarity

from app.config import get_settings
from app.storage.storage_service import StorageService, get_storage_service

logger = logging.getLogger(__name__)

_EMBEDDING_DIM = 384
_MODEL_INSTANCE: Any = None
_MODEL_LOAD_FAILED: bool = False


def _hash_text(text: str) -> str:
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


def _fallback_embedding(text: str, dim: int = _EMBEDDING_DIM) -> List[float]:
    """Deterministic local semantic-hashed n-gram vector fallback if MiniLM weights are offline."""
    vec = np.zeros(dim, dtype=np.float32)
    normalized = re.sub(r"[^a-z0-9\s]", " ", text.lower())

    # Synonym expansion for hospitality domain resilience when offline
    synonym_groups = [
        ({"ac", "a/c", "air", "conditioner", "conditioning", "hvac", "cooling", "temperature", "thermostat", "warm", "hot"}, "hvac_cooling"),
        ({"dirty", "stain", "stained", "stains", "unclean", "dust", "dusty", "hair", "trash", "sheets", "linen", "pillow", "towel"}, "housekeeping_cleanliness"),
        ({"cold", "lukewarm", "food", "breakfast", "dinner", "buffet", "soup", "pasta", "stale", "salty"}, "food_quality"),
        ({"late", "delay", "delayed", "slow", "waited", "minutes", "hour", "room service"}, "service_delay"),
        ({"rude", "attitude", "dismissive", "unprofessional", "impolite", "privacy", "knocking"}, "staff_behavior"),
        ({"shower", "water", "pressure", "sink", "drain", "plumbing", "leak", "leaking"}, "plumbing_water"),
        ({"keycard", "lock", "latch", "locked", "door", "security", "noise"}, "security_access"),
    ]

    tokens = normalized.split()
    features: List[Tuple[str, float]] = [(tok, 1.0) for tok in tokens]
    for i in range(len(tokens) - 1):
        features.append((f"{tokens[i]}_{tokens[i + 1]}", 1.2))
    token_set = set(tokens)
    for group_tokens, concept_tag in synonym_groups:
        overlap = len(token_set & group_tokens)
        if overlap > 0:
            features.append((f"concept:{concept_tag}", 2.2 * math.sqrt(overlap)))

    for feat, weight in features:
        digest = hashlib.md5(feat.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] % 2 == 0) else -1.0
        vec[idx] += sign * weight

    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return vec.tolist()


def _get_sentence_transformer():
    """Lazily load all-MiniLM-L6-v2 once per process."""
    global _MODEL_INSTANCE, _MODEL_LOAD_FAILED
    if _MODEL_INSTANCE is not None:
        return _MODEL_INSTANCE
    if _MODEL_LOAD_FAILED:
        return None

    settings = get_settings()
    try:
        from sentence_transformers import SentenceTransformer

        _MODEL_INSTANCE = SentenceTransformer(settings.EMBEDDING_MODEL)
        return _MODEL_INSTANCE
    except Exception as exc:
        _MODEL_LOAD_FAILED = True
        logger.warning(
            "Could not load SentenceTransformer '%s' (%s). Using deterministic offline vector fallback.",
            settings.EMBEDDING_MODEL,
            exc,
        )
        return None


def encode_texts(texts: List[str]) -> Tuple[List[List[float]], str]:
    """Encode a list of texts into normalized embedding vectors."""
    if not texts:
        return [], "none"

    model = _get_sentence_transformer()
    if model is not None:
        try:
            vectors = model.encode(texts, normalize_embeddings=True)
            return [vec.tolist() for vec in vectors], get_settings().EMBEDDING_MODEL
        except Exception as exc:
            logger.warning("SentenceTransformer encode error (%s); falling back.", exc)

    return [_fallback_embedding(t) for t in texts], "offline_hashed_ngram_fallback"


def get_complaint_embeddings(
    complaints: List[Dict[str, Any]],
    storage: Optional[StorageService] = None,
) -> Tuple[np.ndarray, List[Dict[str, Any]], str]:
    """Return embedding matrix for complaints, reusing cached vectors for unchanged text."""
    store = storage or get_storage_service()
    patterns_data = store.read_json("complaint_patterns.json")
    if not isinstance(patterns_data, dict):
        patterns_data = {}

    cache: Dict[str, Dict[str, Any]] = patterns_data.get("embedding_cache", {}) or {}
    ordered_complaints = [c for c in complaints if c.get("description")]
    if not ordered_complaints:
        return np.zeros((0, _EMBEDDING_DIM), dtype=np.float32), [], "none"

    to_compute_indices: List[int] = []
    to_compute_texts: List[str] = []
    vectors: List[Optional[List[float]]] = [None] * len(ordered_complaints)
    model_used = get_settings().EMBEDDING_MODEL

    for idx, comp in enumerate(ordered_complaints):
        cid = comp["complaint_id"]
        text = comp["description"].strip()
        text_hash = _hash_text(text)
        cached_entry = cache.get(cid)
        if (
            isinstance(cached_entry, dict)
            and cached_entry.get("text_hash") == text_hash
            and isinstance(cached_entry.get("vector"), list)
            and len(cached_entry["vector"]) > 0
        ):
            vectors[idx] = cached_entry["vector"]
            model_used = cached_entry.get("model", model_used)
        else:
            to_compute_indices.append(idx)
            to_compute_texts.append(text)

    if to_compute_texts:
        computed, model_used = encode_texts(to_compute_texts)
        for pos, vec in zip(to_compute_indices, computed):
            comp = ordered_complaints[pos]
            cid = comp["complaint_id"]
            vectors[pos] = vec
            cache[cid] = {
                "text_hash": _hash_text(comp["description"]),
                "model": model_used,
                "vector": [round(float(x), 6) for x in vec],
            }

        patterns_data["embedding_cache"] = cache
        store.write_json("complaint_patterns.json", patterns_data)

    matrix = np.array(vectors, dtype=np.float32)
    return matrix, ordered_complaints, model_used


def compute_similarity_matrix(embeddings: np.ndarray) -> np.ndarray:
    """Compute pairwise cosine similarity matrix clipped to [-1, 1]."""
    if embeddings.shape[0] == 0:
        return np.zeros((0, 0), dtype=np.float32)
    sim = cosine_similarity(embeddings)
    return np.clip(sim, -1.0, 1.0)


def find_similar_complaints(
    target_complaint_id: str,
    complaints: List[Dict[str, Any]],
    threshold: Optional[float] = None,
    top_k: int = 5,
    storage: Optional[StorageService] = None,
) -> List[Dict[str, Any]]:
    """Find the most semantically similar complaints to a given complaint ID."""
    min_sim = threshold if threshold is not None else get_settings().SIMILARITY_THRESHOLD
    embeddings, ordered, _ = get_complaint_embeddings(complaints, storage=storage)
    if len(ordered) < 2:
        return []

    id_to_idx = {c["complaint_id"]: i for i, c in enumerate(ordered)}
    if target_complaint_id not in id_to_idx:
        return []

    target_idx = id_to_idx[target_complaint_id]
    sim_matrix = compute_similarity_matrix(embeddings)
    scores = sim_matrix[target_idx]

    matches: List[Dict[str, Any]] = []
    for idx, score in enumerate(scores):
        if idx == target_idx:
            continue
        score_val = float(score)
        if score_val >= min_sim:
            comp = ordered[idx]
            matches.append(
                {
                    "complaint_id": comp["complaint_id"],
                    "room_number": comp.get("room_number"),
                    "floor": comp.get("floor"),
                    "category": comp.get("category"),
                    "department": comp.get("department"),
                    "description": comp.get("description"),
                    "similarity_score": round(score_val, 4),
                    "created_at": comp.get("created_at"),
                }
            )

    matches.sort(key=lambda item: item["similarity_score"], reverse=True)
    return matches[:top_k]
