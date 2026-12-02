"""Train, evaluate, and persist local ML models for StayLytics HOT-04."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import joblib
import numpy as np
from sklearn.cluster import DBSCAN
from sklearn.compose import ColumnTransformer
from sklearn.decomposition import TruncatedSVD
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    adjusted_rand_score,
    classification_report,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    r2_score,
    roc_auc_score,
    silhouette_score,
)
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from app.ai.complaint_embeddings import compute_similarity_matrix, encode_texts
from app.config import APP_DIR, DATA_DIR
from app.utils.helpers import hours_between, utc_now_iso

logger = logging.getLogger(__name__)

MODELS_DIR: Path = APP_DIR / "ai" / "models"
METRICS_FILE: Path = MODELS_DIR / "training_metrics.json"

CANONICAL_SUBCATEGORY_MAP: Dict[str, str] = {
    "HVAC / Air Conditioning": "HVAC / Air Conditioning",
    "Plumbing & Water Pressure": "Plumbing & Water Supply",
    "Plumbing & Hot Water": "Plumbing & Water Supply",
    "Plumbing & Water Supply": "Plumbing & Water Supply",
    "Electrical & Room Fixtures": "Electrical & Room Fixtures",
    "Linen & Bed Cleanliness": "Linen & Room Cleanliness",
    "Bathroom & Surface Cleanliness": "Linen & Room Cleanliness",
    "Missed Room Cleaning": "Linen & Room Cleanliness",
    "Linen & Room Hygiene": "Linen & Room Cleanliness",
    "Surface Dusting & Waste Removal": "Linen & Room Cleanliness",
    "Room Turnover Cleanliness": "Linen & Room Cleanliness",
    "Linen & Room Cleanliness": "Linen & Room Cleanliness",
    "Food Temperature & Quality": "Dining Quality & Dietary Accuracy",
    "Food Temperature & Taste": "Dining Quality & Dietary Accuracy",
    "Dietary / Wrong Order Accuracy": "Dining Quality & Dietary Accuracy",
    "Food Freshness & Temperature": "Dining Quality & Dietary Accuracy",
    "Dining Quality & Dietary Accuracy": "Dining Quality & Dietary Accuracy",
    "Delivery Delay & Cold Food": "In-Room Dining Delay & Accuracy",
    "Delivery Delay & Missing Items": "In-Room Dining Delay & Accuracy",
    "Delivery Delay & Unresponsive Phone": "In-Room Dining Delay & Accuracy",
    "In-Room Dining Delay & Accuracy": "In-Room Dining Delay & Accuracy",
    "Rude Front Desk Conduct": "Staff Conduct & Professionalism",
    "Unprofessional Front Desk Attitude": "Staff Conduct & Professionalism",
    "Privacy / Protocol Violation": "Staff Conduct & Professionalism",
    "Staff Conduct & Professionalism": "Staff Conduct & Professionalism",
    "Keycard & Door Lock Access": "Access Control, Locks & Safety",
    "Door Lock Malfunction": "Access Control, Locks & Safety",
    "Corridor Noise Disturbance": "Access Control, Locks & Safety",
    "Access Control, Locks & Safety": "Access Control, Locks & Safety",
    "Check-in Delay & Billing Error": "Check-in, Billing & Reception",
    "Billing Discrepancy": "Check-in, Billing & Reception",
    "Check-in, Billing & Reception": "Check-in, Billing & Reception",
    "Wi-Fi & Connectivity": "Wi-Fi & Connectivity",
    "Amenities & Facility Requests": "Amenities & Facility Requests",
}


def _canonical_subcategory(category: str, subcategory: str) -> str:
    if subcategory in CANONICAL_SUBCATEGORY_MAP:
        return CANONICAL_SUBCATEGORY_MAP[subcategory]
    fallback_by_cat = {
        "Maintenance": "HVAC / Air Conditioning",
        "Housekeeping": "Linen & Room Cleanliness",
        "Food and Beverage": "Dining Quality & Dietary Accuracy",
        "Room Service": "In-Room Dining Delay & Accuracy",
        "Staff Behavior": "Staff Conduct & Professionalism",
        "Security": "Access Control, Locks & Safety",
        "Front Office": "Check-in, Billing & Reception",
        "Other": "Amenities & Facility Requests",
    }
    return fallback_by_cat.get(category, "Amenities & Facility Requests")


def _extract_floor_num(room_number: str) -> int:
    m = re.search(r"(\d+)", str(room_number or ""))
    if not m:
        return 1
    num = m.group(1)
    if len(num) <= 2:
        return 1
    return int(num[:-2])


def _load_training_records(extra_records: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    sample_path = DATA_DIR / "sample_complaints.json"
    if not sample_path.exists():
        raise FileNotFoundError(f"Training dataset not found at {sample_path}")
    records: List[Dict[str, Any]] = json.loads(sample_path.read_text(encoding="utf-8"))

    seen_ids = {r.get("complaint_id") for r in records if isinstance(r, dict)}
    if extra_records:
        for rec in extra_records:
            cid = rec.get("complaint_id")
            if cid and cid not in seen_ids and rec.get("description") and rec.get("category"):
                records.append(rec)
                seen_ids.add(cid)
    return records


def _train_text_classifier(
    embeddings: np.ndarray,
    labels: List[str],
    estimator,
    test_size: float = 0.2,
) -> Tuple[Any, Dict[str, Any]]:
    """Perform stratified 80/20 train/test split, 5-fold CV, and final refit on all data or train."""
    y = np.array(labels)
    X_train, X_test, y_train, y_test = train_test_split(
        embeddings,
        y,
        test_size=test_size,
        random_state=42,
        stratify=y,
    )

    estimator.fit(X_train, y_train)
    y_train_pred = estimator.predict(X_train)
    y_test_pred = estimator.predict(X_test)

    train_acc = float(accuracy_score(y_train, y_train_pred))
    test_acc = float(accuracy_score(y_test, y_test_pred))
    weighted_f1 = float(f1_score(y_test, y_test_pred, average="weighted", zero_division=0))
    macro_f1 = float(f1_score(y_test, y_test_pred, average="macro", zero_division=0))

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    cv_scores = cross_val_score(estimator, embeddings, y, cv=cv, scoring="accuracy")

    report = classification_report(y_test, y_test_pred, output_dict=True, zero_division=0)

    metrics = {
        "train_samples": int(len(X_train)),
        "test_samples": int(len(X_test)),
        "num_classes": int(len(np.unique(y))),
        "classes": sorted(np.unique(y).tolist()),
        "train_accuracy": round(train_acc, 4),
        "test_accuracy": round(test_acc, 4),
        "test_accuracy_percent": round(test_acc * 100.0, 2),
        "weighted_f1": round(weighted_f1, 4),
        "macro_f1": round(macro_f1, 4),
        "cv_5fold_mean_accuracy": round(float(cv_scores.mean()), 4),
        "cv_5fold_std": round(float(cv_scores.std()), 4),
        "per_class_f1": {
            cls: round(float(vals["f1-score"]), 4)
            for cls, vals in report.items()
            if isinstance(vals, dict) and cls not in ("macro avg", "weighted avg")
        },
    }

    # Refit on full dataset for production inference after recording honest test metrics
    estimator.fit(embeddings, y)
    return estimator, metrics


def _train_hybrid_classifier(
    descriptions: List[str],
    embeddings: np.ndarray,
    labels: List[str],
    estimator_factory,
    test_size: float = 0.2,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Train with strict split-isolated TF-IDF + MiniLM embeddings (zero test leakage)."""
    y = np.array(labels)
    desc_arr = np.array(descriptions, dtype=object)
    idx = np.arange(len(y))
    train_idx, test_idx = train_test_split(idx, test_size=test_size, random_state=42, stratify=y)

    def _fit_transform_pair(tr_i: np.ndarray, te_i: np.ndarray):
        vec = TfidfVectorizer(ngram_range=(1, 2), max_features=500, sublinear_tf=True)
        tr_tf = vec.fit_transform(desc_arr[tr_i]).toarray().astype(np.float32)
        te_tf = vec.transform(desc_arr[te_i]).toarray().astype(np.float32)
        return np.hstack([embeddings[tr_i], tr_tf]), np.hstack([embeddings[te_i], te_tf]), vec

    X_tr, X_te, _ = _fit_transform_pair(train_idx, test_idx)
    est = estimator_factory()
    est.fit(X_tr, y[train_idx])
    y_tr_pred = est.predict(X_tr)
    y_te_pred = est.predict(X_te)

    train_acc = float(accuracy_score(y[train_idx], y_tr_pred))
    test_acc = float(accuracy_score(y[test_idx], y_te_pred))
    weighted_f1 = float(f1_score(y[test_idx], y_te_pred, average="weighted", zero_division=0))
    macro_f1 = float(f1_score(y[test_idx], y_te_pred, average="macro", zero_division=0))

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    cv_accs: List[float] = []
    for f_tr, f_te in cv.split(idx, y):
        fX_tr, fX_te, _ = _fit_transform_pair(f_tr, f_te)
        f_est = estimator_factory()
        f_est.fit(fX_tr, y[f_tr])
        cv_accs.append(float(accuracy_score(y[f_te], f_est.predict(fX_te))))

    report = classification_report(y[test_idx], y_te_pred, output_dict=True, zero_division=0)
    metrics = {
        "train_samples": int(len(train_idx)),
        "test_samples": int(len(test_idx)),
        "num_classes": int(len(np.unique(y))),
        "classes": sorted(np.unique(y).tolist()),
        "train_accuracy": round(train_acc, 4),
        "test_accuracy": round(test_acc, 4),
        "test_accuracy_percent": round(test_acc * 100.0, 2),
        "weighted_f1": round(weighted_f1, 4),
        "macro_f1": round(macro_f1, 4),
        "cv_5fold_mean_accuracy": round(float(np.mean(cv_accs)), 4),
        "cv_5fold_std": round(float(np.std(cv_accs)), 4),
        "per_class_f1": {
            cls: round(float(vals["f1-score"]), 4)
            for cls, vals in report.items()
            if isinstance(vals, dict) and cls not in ("macro avg", "weighted avg")
        },
    }

    # Final refit on full dataset for production inference
    final_vec = TfidfVectorizer(ngram_range=(1, 2), max_features=500, sublinear_tf=True)
    full_tf = final_vec.fit_transform(desc_arr).toarray().astype(np.float32)
    final_est = estimator_factory()
    final_est.fit(np.hstack([embeddings, full_tf]), y)
    return {"tfidf": final_vec, "model": final_est}, metrics


def _tune_and_evaluate_dbscan(
    embeddings: np.ndarray,
    subcategories: List[str],
) -> Dict[str, Any]:
    """Evaluate DBSCAN clustering over candidate cosine eps values with coverage floor."""
    sim_matrix = compute_similarity_matrix(embeddings)
    dist_matrix = np.clip(1.0 - sim_matrix, 0.0, 2.0)

    best_cfg: Optional[Dict[str, Any]] = None
    best_score = -1.0

    for eps in (0.32, 0.36, 0.40, 0.44, 0.48, 0.52):
        labels = DBSCAN(eps=eps, min_samples=2, metric="precomputed").fit_predict(dist_matrix)
        non_noise_mask = labels != -1
        unique_clusters = set(labels[non_noise_mask].tolist())
        coverage = float(non_noise_mask.mean())
        if len(unique_clusters) < 3 or coverage < 0.25:
            continue

        sil = float(
            silhouette_score(
                dist_matrix[np.ix_(non_noise_mask, non_noise_mask)],
                labels[non_noise_mask],
                metric="precomputed",
            )
        )
        ari = float(adjusted_rand_score(np.array(subcategories)[non_noise_mask], labels[non_noise_mask]))
        composite = 0.45 * sil + 0.35 * ari + 0.20 * coverage

        if composite > best_score:
            best_score = composite
            best_cfg = {
                "recommended_eps": eps,
                "min_samples": 2,
                "clusters_found": len(unique_clusters),
                "clustered_ratio": round(coverage, 4),
                "silhouette_score": round(sil, 4),
                "adjusted_rand_index": round(ari, 4),
            }

    return best_cfg or {
        "recommended_eps": 0.44,
        "min_samples": 2,
        "clusters_found": 0,
        "clustered_ratio": 0.0,
        "silhouette_score": 0.0,
        "adjusted_rand_index": 0.0,
    }


def _train_operations_models(
    records: List[Dict[str, Any]],
    embeddings: np.ndarray,
) -> Tuple[Any, Any, Dict[str, Any]]:
    """Train RandomForestRegressor (resolution time) and RandomForestClassifier (SLA breach risk)."""
    resolved_rows: List[Dict[str, Any]] = []
    resolved_embs: List[np.ndarray] = []

    for rec, emb in zip(records, embeddings):
        if rec.get("created_at") and rec.get("resolved_at"):
            try:
                res_hours = hours_between(rec["created_at"], rec["resolved_at"])
            except Exception:
                continue
            sla_hours = float(rec.get("assignment", {}).get("sla_hours", 4))
            breached = int(res_hours > sla_hours)
            resolved_rows.append(
                {
                    "category": rec.get("category", "Other"),
                    "urgency": rec.get("urgency", "Medium"),
                    "department": rec.get("department", "Guest Relations Department"),
                    "floor_num": _extract_floor_num(rec.get("room_number", "101")),
                    "sla_hours": sla_hours,
                    "word_count": len(rec.get("description", "").split()),
                    "res_hours": res_hours,
                    "sla_breached": breached,
                }
            )
            resolved_embs.append(emb)

    emb_arr = np.array(resolved_embs, dtype=np.float32)
    svd = TruncatedSVD(n_components=min(12, emb_arr.shape[1] - 1), random_state=42)
    emb_reduced = svd.fit_transform(emb_arr)

    # Build structured feature matrix
    cat_vals = np.array(
        [[r["category"], r["urgency"], r["department"]] for r in resolved_rows], dtype=object
    )
    num_vals = np.array(
        [[r["floor_num"], r["sla_hours"], r["word_count"]] for r in resolved_rows],
        dtype=np.float32,
    )
    X_all = np.hstack([cat_vals, num_vals, emb_reduced])
    y_hours = np.array([r["res_hours"] for r in resolved_rows], dtype=np.float32)
    y_breach = np.array([r["sla_breached"] for r in resolved_rows], dtype=np.int32)

    indices = np.arange(len(resolved_rows))
    train_idx, test_idx = train_test_split(
        indices, test_size=0.2, random_state=42, stratify=y_breach
    )

    def _build_preprocessor() -> ColumnTransformer:
        return ColumnTransformer(
            transformers=[
                ("cats", OneHotEncoder(handle_unknown="ignore"), [0, 1, 2]),
                ("nums", StandardScaler(), list(range(3, X_all.shape[1]))),
            ]
        )

    reg_pipeline = Pipeline(
        steps=[
            ("prep", _build_preprocessor()),
            ("rf", RandomForestRegressor(n_estimators=250, max_depth=12, random_state=42)),
        ]
    )
    reg_pipeline.fit(X_all[train_idx], y_hours[train_idx])
    y_hours_pred = reg_pipeline.predict(X_all[test_idx])

    mae = float(mean_absolute_error(y_hours[test_idx], y_hours_pred))
    rmse = float(np.sqrt(mean_squared_error(y_hours[test_idx], y_hours_pred)))
    r2 = float(r2_score(y_hours[test_idx], y_hours_pred))
    within_1h = float(np.mean(np.abs(y_hours[test_idx] - y_hours_pred) <= 1.0))

    clf_pipeline = Pipeline(
        steps=[
            ("prep", _build_preprocessor()),
            (
                "rf",
                RandomForestClassifier(
                    n_estimators=250,
                    max_depth=10,
                    class_weight="balanced",
                    random_state=42,
                ),
            ),
        ]
    )
    clf_pipeline.fit(X_all[train_idx], y_breach[train_idx])
    y_breach_pred = clf_pipeline.predict(X_all[test_idx])
    y_breach_prob = clf_pipeline.predict_proba(X_all[test_idx])[:, 1]

    breach_acc = float(accuracy_score(y_breach[test_idx], y_breach_pred))
    breach_f1 = float(f1_score(y_breach[test_idx], y_breach_pred, average="weighted", zero_division=0))
    try:
        breach_auc = float(roc_auc_score(y_breach[test_idx], y_breach_prob))
    except ValueError:
        breach_auc = 0.0

    # Refit both on all resolved rows
    reg_pipeline.fit(X_all, y_hours)
    clf_pipeline.fit(X_all, y_breach)

    ops_bundle = {
        "svd": svd,
        "regressor": reg_pipeline,
        "classifier": clf_pipeline,
    }
    ops_metrics = {
        "total_resolved_samples": int(len(resolved_rows)),
        "train_samples": int(len(train_idx)),
        "test_samples": int(len(test_idx)),
        "sla_breach_positive_rate": round(float(y_breach.mean()), 4),
        "resolution_time_regressor": {
            "algorithm": "RandomForestRegressor (n_estimators=250)",
            "mae_hours": round(mae, 4),
            "rmse_hours": round(rmse, 4),
            "r2_score": round(r2, 4),
            "within_1_hour_accuracy": round(within_1h, 4),
            "within_1_hour_accuracy_percent": round(within_1h * 100.0, 2),
        },
        "sla_breach_classifier": {
            "algorithm": "RandomForestClassifier (n_estimators=250, balanced)",
            "test_accuracy": round(breach_acc, 4),
            "test_accuracy_percent": round(breach_acc * 100.0, 2),
            "weighted_f1": round(breach_f1, 4),
            "roc_auc": round(breach_auc, 4),
        },
    }
    return ops_bundle["regressor"], ops_bundle, ops_metrics


def train_all_models(extra_records: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Train all recommended ML models on 80/20 splits, evaluate, and save artifacts."""
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    records = _load_training_records(extra_records=extra_records)

    descriptions = [r["description"] for r in records]
    categories = [r["category"] for r in records]
    subcategories = [
        _canonical_subcategory(r["category"], r.get("subcategory", "")) for r in records
    ]
    urgencies = [r["urgency"] for r in records]
    sentiments = [r["sentiment"] for r in records]

    vectors, embedding_model_used = encode_texts(descriptions)
    embeddings = np.array(vectors, dtype=np.float32)

    # 1. Category Classifier: MiniLM + LogisticRegression
    cat_model, cat_metrics = _train_text_classifier(
        embeddings,
        categories,
        LogisticRegression(max_iter=1000, class_weight="balanced", C=4.0, random_state=42),
    )
    cat_metrics["algorithm"] = f"{embedding_model_used} + LogisticRegression(balanced)"
    joblib.dump(cat_model, MODELS_DIR / "category_model.joblib")

    # 2. Subcategory Classifier: MiniLM + LogisticRegression
    subcat_model, subcat_metrics = _train_text_classifier(
        embeddings,
        subcategories,
        LogisticRegression(max_iter=1000, class_weight="balanced", C=4.0, random_state=42),
    )
    subcat_metrics["algorithm"] = f"{embedding_model_used} + LogisticRegression(balanced)"
    joblib.dump(subcat_model, MODELS_DIR / "subcategory_model.joblib")

    # 3. Urgency Predictor: Hybrid (MiniLM + TF-IDF) + LogisticRegression
    urg_bundle, urg_metrics = _train_hybrid_classifier(
        descriptions,
        embeddings,
        urgencies,
        lambda: LogisticRegression(max_iter=1000, class_weight="balanced", C=1.5, random_state=42),
    )
    urg_metrics["algorithm"] = f"{embedding_model_used} + TF-IDF + LogisticRegression(balanced)"
    joblib.dump(urg_bundle, MODELS_DIR / "urgency_model.joblib")

    # 4. Sentiment Analyzer: Hybrid (MiniLM + TF-IDF) + LogisticRegression(balanced)
    sent_bundle, sent_metrics = _train_hybrid_classifier(
        descriptions,
        embeddings,
        sentiments,
        lambda: LogisticRegression(max_iter=1000, class_weight="balanced", C=2.0, random_state=42),
    )
    sent_metrics["algorithm"] = f"{embedding_model_used} + TF-IDF + LogisticRegression(balanced)"
    joblib.dump(sent_bundle, MODELS_DIR / "sentiment_model.joblib")

    # 5. Complaint DNA Clustering Evaluation: DBSCAN tuning
    dbscan_metrics = _tune_and_evaluate_dbscan(embeddings, subcategories)

    # 6. Resolution Time & SLA Breach Risk: RandomForestRegressor + RandomForestClassifier
    _, ops_bundle, ops_metrics = _train_operations_models(records, embeddings)
    joblib.dump(ops_bundle, MODELS_DIR / "operations_models.joblib")

    summary = {
        "trained_at": utc_now_iso(),
        "dataset_total_samples": len(records),
        "train_test_split": "80% train / 20% stratified test",
        "embedding_model": embedding_model_used,
        "models": {
            "category_classifier": cat_metrics,
            "subcategory_classifier": subcat_metrics,
            "urgency_predictor": urg_metrics,
            "sentiment_analyzer": sent_metrics,
            "complaint_dna_clustering": dbscan_metrics,
            "operations_predictors": ops_metrics,
        },
    }
    METRICS_FILE.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    results = train_all_models()
    print(json.dumps(results, indent=2))
