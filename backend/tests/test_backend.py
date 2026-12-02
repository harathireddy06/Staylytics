"""Comprehensive pytest suite for HOT-04 backend including server-side auth & RBAC."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.ai.complaint_classifier import classify_complaint, classify_with_rules
from app.ai import complaint_intelligence
from app.config import DATA_DIR, get_settings
from app.main import create_app
from app.routes import complaint_intelligence_routes
from app.services.assignment_service import assign_department
from app.storage.storage_service import (
    StorageRecordConditionError,
    StorageService,
    get_storage_service,
    set_storage_service,
)


def _login_headers(client: TestClient, email: str, password: str) -> dict[str, str]:
    resp = client.post("/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def isolated_client(tmp_path: Path):
    """Provide a FastAPI TestClient backed by an isolated temporary JSON storage directory."""
    original_storage = get_storage_service()
    test_storage = StorageService(storage_dir=tmp_path / "storage")

    src_depts = Path(__file__).resolve().parent.parent / "app" / "storage" / "departments.json"
    if src_depts.exists():
        shutil.copy2(src_depts, test_storage.storage_dir / "departments.json")

    set_storage_service(test_storage)
    app = create_app()
    with TestClient(app) as client:
        yield client, test_storage

    set_storage_service(original_storage)


def test_storage_service_persistence_and_corrupt_recovery(tmp_path: Path):
    """Verify JSON auto-creation, CRUD helpers, persistence, and corrupt JSON recovery."""
    storage_dir = tmp_path / "persist_store"
    store = StorageService(storage_dir=storage_dir)

    for fname in (
        "complaints.json",
        "departments.json",
        "recovery_actions.json",
        "feedback.json",
        "users.json",
        "sessions.json",
        "complaint_patterns.json",
    ):
        assert (storage_dir / fname).exists()

    rec = {"complaint_id": "CMP-TEST-1", "room_number": "101", "status": "Submitted"}
    store.add_record("complaints.json", rec, id_field="complaint_id")
    assert store.get_record_by_id("complaints.json", "CMP-TEST-1") == rec

    updated = store.update_record(
        "complaints.json", "CMP-TEST-1", {"status": "Assigned"}, id_field="complaint_id"
    )
    assert updated is not None
    assert updated["status"] == "Assigned"

    reloaded = StorageService(storage_dir=storage_dir)
    assert len(reloaded.get_all_records("complaints.json")) == 1
    assert reloaded.get_record_by_id("complaints.json", "CMP-TEST-1")["status"] == "Assigned"
    reloaded.add_record(
        "complaints.json",
        {"complaint_id": "CMP-DELETE-1", "status": "Assigned"},
        id_field="complaint_id",
    )
    with pytest.raises(StorageRecordConditionError):
        reloaded.delete_record(
            "complaints.json",
            "CMP-DELETE-1",
            condition=lambda record: record.get("status") == "Resolved",
        )
    assert reloaded.get_record_by_id("complaints.json", "CMP-DELETE-1") is not None
    deleted = reloaded.delete_record(
        "complaints.json",
        "CMP-DELETE-1",
        condition=lambda record: record.get("status") == "Assigned",
    )
    assert deleted["complaint_id"] == "CMP-DELETE-1"

    (storage_dir / "feedback.json").write_text("{invalid json", encoding="utf-8")
    recovered = reloaded.read_json("feedback.json")
    assert recovered == []
    backups = list(storage_dir.glob("feedback.corrupt.*.json"))
    assert len(backups) == 1


def test_sample_dataset_exists_and_has_30_plus_records():
    """Verify sample_complaints.json contains >= 30 realistic records marked as sample data."""
    sample_path = DATA_DIR / "sample_complaints.json"
    assert sample_path.exists()
    records = json.loads(sample_path.read_text(encoding="utf-8"))
    assert len(records) >= 30
    assert all(r.get("is_sample_data") is True for r in records)


def test_ai_classifier_fallback_and_assignment():
    """Verify structured classification and department assignment without API keys."""
    res_ac = classify_with_rules("The AC is not cooling and room temperature is too high.", "305")
    assert res_ac.category == "Maintenance"
    assert res_ac.urgency in ("High", "Critical")
    assert res_ac.sentiment in ("Negative", "Frustrated")
    assert res_ac.source == "rule_based_fallback"

    res_main = classify_complaint("Receptionist was very rude and dismissive at front desk.", "102")
    assert res_main.category == "Staff Behavior"
    assert res_main.source in ("local_ml_model", "rule_based_fallback")

    assign_maint = assign_department("Maintenance", "High")
    assert assign_maint.department_name == "Maintenance Department"
    assert assign_maint.priority == "High"
    assert assign_maint.escalation_required is True

    assign_hr = assign_department("Staff Behavior", "Critical")
    assert assign_hr.department_name == "Front Office / HR"
    assert assign_hr.priority == "Immediate"


def test_server_side_auth_register_login_refresh_logout_and_rbac(isolated_client):
    """Test registration, password hashing, JWT refresh rotation, logout revocation, and RBAC."""
    client, store = isolated_client
    settings = get_settings()

    # Unauthenticated access is rejected with 401
    assert client.get("/auth/me").status_code == 401
    assert client.get("/complaints").status_code == 401
    assert client.get("/dashboard/summary").status_code == 401

    # Self-registering as staff/manager without invite code is forbidden (403)
    bad_role = client.post(
        "/auth/register",
        json={
            "full_name": "Unauthorized Escalator",
            "email": "escalate@example.com",
            "password": "Password123",
            "role": "manager",
        },
    )
    assert bad_role.status_code == 403
    missing_staff_department = client.post(
        "/auth/register",
        json={
            "full_name": "Staff Without Department",
            "email": "staff-no-department@example.com",
            "password": "Password123",
            "role": "staff",
        },
    )
    assert missing_staff_department.status_code == 422

    # Register Guest A
    reg_a = client.post(
        "/auth/register",
        json={
            "full_name": "Guest Alice",
            "email": "alice@example.com",
            "password": "Password123",
            "room_number": "305",
        },
    )
    assert reg_a.status_code == 201
    reg_a_body = reg_a.json()
    assert reg_a_body["user"]["role"] == "guest"
    assert "password_hash" not in reg_a_body["user"]
    guest_a_headers = {"Authorization": f"Bearer {reg_a_body['access_token']}"}
    guest_a_refresh = reg_a_body["refresh_token"]

    # Stored user must have bcrypt hash, never plaintext
    stored_users = store.get_all_records("users.json")
    alice = next(u for u in stored_users if u["email"] == "alice@example.com")
    assert alice["password_hash"] != "Password123"
    assert alice["password_hash"].startswith("$2")

    # Wrong password returns 401
    bad_login = client.post(
        "/auth/login",
        json={"email": "alice@example.com", "password": "WrongPassword99"},
    )
    assert bad_login.status_code == 401

    # Register Guest B
    reg_b = client.post(
        "/auth/register",
        json={
            "full_name": "Guest Bob",
            "email": "bob@example.com",
            "password": "Password123",
            "room_number": "404",
        },
    )
    assert reg_b.status_code == 201
    guest_b_headers = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

    # Guest A submits complaint; Guest B cannot read or track Guest A's complaint
    c_resp = client.post(
        "/complaints",
        headers=guest_a_headers,
        json={"room_number": "305", "description": "AC is not cooling at all."},
    )
    assert c_resp.status_code == 201
    cid = c_resp.json()["complaint_id"]
    assert client.get(f"/complaints/{cid}", headers=guest_a_headers).status_code == 200
    assert client.get(f"/complaints/{cid}", headers=guest_b_headers).status_code == 403
    assert client.get(f"/complaints/{cid}/track", headers=guest_b_headers).status_code == 403

    # Guest cannot access staff/manager endpoints
    assert client.get("/dashboard/summary", headers=guest_a_headers).status_code == 403
    assert client.get("/dna/patterns", headers=guest_a_headers).status_code == 403
    assert client.get("/root-cause/analyze", headers=guest_a_headers).status_code == 403

    # Staff registration with valid invite code works if configured
    if settings.STAFF_INVITE_CODE:
        staff_reg = client.post(
            "/auth/register",
            json={
                "full_name": "New Technician",
                "email": "tech@example.com",
                "password": "Password123",
                "role": "staff",
                "department": "Maintenance Department",
                "invite_code": settings.STAFF_INVITE_CODE,
            },
        )
        assert staff_reg.status_code == 201
        assert staff_reg.json()["user"]["role"] == "staff"

    # Refresh token rotation works and invalidates old refresh token
    ref_resp = client.post("/auth/refresh", json={"refresh_token": guest_a_refresh})
    assert ref_resp.status_code == 200
    new_access = ref_resp.json()["access_token"]
    new_headers = {"Authorization": f"Bearer {new_access}"}
    assert client.get("/auth/me", headers=new_headers).status_code == 200

    # Replaying the rotated old refresh token fails and revokes session
    replay_resp = client.post("/auth/refresh", json={"refresh_token": guest_a_refresh})
    assert replay_resp.status_code == 401

    # After replay-triggered revocation, the session's access token is also rejected
    assert client.get("/auth/me", headers=new_headers).status_code == 401

    # Fresh login + logout revokes session server-side
    fresh_headers = _login_headers(client, "alice@example.com", "Password123")
    assert client.get("/auth/me", headers=fresh_headers).status_code == 200
    out_resp = client.post("/auth/logout", headers=fresh_headers)
    assert out_resp.status_code == 200
    assert out_resp.json()["session_revoked"] is True
    assert client.get("/auth/me", headers=fresh_headers).status_code == 401


def test_complaint_submission_tracking_and_status_transitions(isolated_client):
    """Test POST /complaints, GET /complaints/{id}, tracking, and valid/invalid status PATCH."""
    client, store = isolated_client
    guest_headers = _login_headers(client, "guest@staylytics.demo", "GuestPass123")
    staff_headers = _login_headers(client, "staff@staylytics.demo", "StaffPass123")

    resp = client.post(
        "/complaints",
        headers=guest_headers,
        json={
            "guest_name": "Test Guest",
            "room_number": "307",
            "description": "The air conditioner is blowing warm air and not cooling.",
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    cid = body["complaint_id"]
    assert cid.startswith("CMP-")
    assert body["status"] == "Assigned"
    assert body["category"] == "Maintenance"
    assert body["department"] == "Maintenance Department"
    assert body["complaint"]["is_sample_data"] is False

    persisted = store.get_record_by_id("complaints.json", cid)
    assert persisted is not None
    assert persisted["room_number"] == "307"

    assert client.get(f"/complaints/{cid}", headers=guest_headers).status_code == 200

    track_resp = client.get(f"/complaints/{cid}/track", headers=guest_headers)
    assert track_resp.status_code == 200
    track_data = track_resp.json()
    assert track_data["current_status"] == "Assigned"
    assert len(track_data["status_history"]) == 2
    assert "In Progress" in track_data["allowed_next_statuses"]

    # Guest cannot update complaint status
    assert (
        client.patch(
            f"/complaints/{cid}/status",
            headers=guest_headers,
            json={"status": "In Progress"},
        ).status_code
        == 403
    )

    # Staff can transition Assigned -> In Progress -> Resolved -> Closed
    for next_status in ("In Progress", "Resolved", "Closed"):
        patch_resp = client.patch(
            f"/complaints/{cid}/status",
            headers=staff_headers,
            json={"status": next_status, "updated_by": "Engineer Bob", "notes": f"Moved to {next_status}"},
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json()["status"] == next_status

    invalid_resp = client.patch(
        f"/complaints/{cid}/status",
        headers=staff_headers,
        json={"status": "In Progress", "updated_by": "Engineer Bob"},
    )
    assert invalid_resp.status_code == 400
    assert "Invalid status transition" in invalid_resp.json()["detail"]

    assert client.get("/complaints/CMP-DOES-NOT-EXIST", headers=staff_headers).status_code == 404


def test_complaint_validation_and_image_upload_security(isolated_client):
    """Test payload validation and uploaded image extension/size security checks."""
    client, _ = isolated_client
    guest_headers = _login_headers(client, "guest@staylytics.demo", "GuestPass123")

    bad_resp = client.post(
        "/complaints",
        headers=guest_headers,
        json={"room_number": "101", "description": "bad"},
    )
    assert bad_resp.status_code == 422

    traversal_resp = client.post(
        "/complaints",
        headers=guest_headers,
        json={
            "room_number": "101",
            "description": "Dirty carpet near entrance.",
            "image_path": "../../etc/passwd.jpg",
        },
    )
    assert traversal_resp.status_code == 422

    bad_upload = client.post(
        "/complaints/upload-image",
        headers=guest_headers,
        files={"file": ("malware.exe", b"MZ1234567890", "application/octet-stream")},
    )
    assert bad_upload.status_code == 400

    png_header = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    good_upload = client.post(
        "/complaints/upload-image",
        headers=guest_headers,
        files={"file": ("room_issue.png", png_header, "image/png")},
    )
    assert good_upload.status_code == 201
    uploaded_rel = good_upload.json()["image_path"]
    assert uploaded_rel.startswith("uploads/")
    uploaded_file = Path(__file__).resolve().parent.parent / uploaded_rel
    if uploaded_file.exists():
        uploaded_file.unlink()


def test_guest_only_submission_and_department_scoped_staff_access(isolated_client):
    """Verify guest-only intake and exact department checks for staff reads and updates."""
    client, store = isolated_client
    guest_headers = _login_headers(client, "guest@staylytics.demo", "GuestPass123")
    staff_headers = _login_headers(client, "staff@staylytics.demo", "StaffPass123")
    manager_headers = _login_headers(client, "manager@staylytics.demo", "ManagerPass123")

    staff_submission = client.post(
        "/complaints",
        headers=staff_headers,
        json={"room_number": "101", "description": "A test issue from staff."},
    )
    assert staff_submission.status_code == 403
    assert client.post(
        "/complaints/upload-image",
        headers=staff_headers,
        files={"file": ("image.png", b"\x89PNG\r\n\x1a\n", "image/png")},
    ).status_code == 403

    store.write_json(
        "complaints.json",
        [
            {
                "complaint_id": "CMP-HK-PRIVATE",
                "submitted_by_user_id": "another-guest",
                "status": "Assigned",
                "department": "Housekeeping Department",
                "department_id": "DEPT-HK",
                "description": "A housekeeping complaint.",
                "created_at": "2025-01-01T10:00:00+00:00",
                "is_sample_data": False,
            }
        ],
    )
    assert client.get("/complaints/CMP-HK-PRIVATE", headers=staff_headers).status_code == 403
    assert client.get("/complaints/CMP-HK-PRIVATE/track", headers=staff_headers).status_code == 403
    assert client.get(
        "/complaints/CMP-HK-PRIVATE/root-cause", headers=staff_headers
    ).status_code == 403
    assert client.patch(
        "/complaints/CMP-HK-PRIVATE/status",
        headers=staff_headers,
        json={"status": "In Progress"},
    ).status_code == 403
    assert client.post(
        "/recovery/simulate",
        headers=staff_headers,
        json={"complaint_id": "CMP-HK-PRIVATE"},
    ).status_code == 403
    staff_list = client.get("/complaints?include_sample=false", headers=staff_headers).json()
    assert staff_list["total"] == 0
    assert client.get("/complaints/CMP-HK-PRIVATE", headers=manager_headers).status_code == 200
    assert client.get("/complaints/CMP-HK-PRIVATE", headers=guest_headers).status_code == 403


def test_manager_only_resolved_complaint_deletion_invalidates_patterns(isolated_client):
    """Reject pending deletion; delete resolved cases and invalidate their derived cache."""
    client, store = isolated_client
    guest_headers = _login_headers(client, "guest@staylytics.demo", "GuestPass123")
    staff_headers = _login_headers(client, "staff@staylytics.demo", "StaffPass123")
    manager_headers = _login_headers(client, "manager@staylytics.demo", "ManagerPass123")
    complaint_id = "CMP-DELETE-ME"
    store.write_json(
        "complaints.json",
        [
            {
                "complaint_id": complaint_id,
                "status": "Assigned",
                "department": "Maintenance Department",
                "department_id": "DEPT-MAINT",
                "description": "The air conditioner is not cooling.",
                "created_at": "2025-01-01T10:00:00+00:00",
                "is_sample_data": False,
            }
        ],
    )
    store.write_json(
        "complaint_patterns.json",
        {
            "generated_at": "2025-01-01T10:00:00+00:00",
            "clusters": [{"complaint_ids": [complaint_id]}],
            "embedding_cache": {complaint_id: {"vector": [0.1]}},
        },
    )

    assert client.delete(f"/complaints/{complaint_id}", headers=guest_headers).status_code == 403
    assert client.delete(f"/complaints/{complaint_id}", headers=staff_headers).status_code == 403
    assert client.delete(f"/complaints/{complaint_id}", headers=manager_headers).status_code == 409
    store.update_record(
        "complaints.json",
        complaint_id,
        {"status": "Resolved"},
        id_field="complaint_id",
    )
    deleted = client.delete(f"/complaints/{complaint_id}", headers=manager_headers)
    assert deleted.status_code == 200
    assert store.get_record_by_id("complaints.json", complaint_id) is None
    patterns = store.read_json("complaint_patterns.json")
    assert patterns["generated_at"] is None
    assert patterns["clusters"] == []
    assert complaint_id not in patterns["embedding_cache"]


def test_complaint_dna_semantic_clustering_and_root_cause(isolated_client):
    """Test Complaint DNA grouping for semantically similar AC complaints and root-cause hypotheses."""
    client, store = isolated_client
    guest_headers = _login_headers(client, "guest@staylytics.demo", "GuestPass123")
    staff_headers = _login_headers(client, "staff@staylytics.demo", "StaffPass123")
    manager_headers = _login_headers(client, "manager@staylytics.demo", "ManagerPass123")

    store.write_json("complaints.json", [])
    ac_descriptions = [
        ("301", "AC is not cooling."),
        ("302", "Air conditioner is not working."),
        ("303", "Room temperature is too high."),
    ]
    created_ids = []
    for room, desc in ac_descriptions:
        r = client.post(
            "/complaints",
            headers=guest_headers,
            json={"room_number": room, "description": desc},
        )
        assert r.status_code == 201
        created_ids.append(r.json()["complaint_id"])

    dna_resp = client.get("/dna/patterns", headers=manager_headers)
    assert dna_resp.status_code == 200
    dna = dna_resp.json()
    assert dna["total_complaints_analyzed"] == 3
    assert dna["cluster_count"] >= 1
    assert max(cl["complaint_count"] for cl in dna["clusters"]) >= 2

    sim_resp = client.get(f"/dna/similar/{created_ids[0]}?threshold=0.3", headers=staff_headers)
    assert sim_resp.status_code == 200
    assert sim_resp.json()["similar_count"] >= 1

    patterns_file = store.read_json("complaint_patterns.json")
    assert len(patterns_file.get("embedding_cache", {})) == 3

    rc_resp = client.get("/root-cause/analyze?use_ai_refinement=false", headers=manager_headers)
    assert rc_resp.status_code == 200
    rc = rc_resp.json()
    assert rc["hypothesis_count"] >= 1
    first_h = rc["hypotheses"][0]
    assert first_h["is_confirmed_root_cause"] is False


def test_recovery_simulator_and_management_approval(isolated_client):
    """Test POST /recovery/simulate and manager-only approval workflow."""
    client, _ = isolated_client
    guest_headers = _login_headers(client, "guest@staylytics.demo", "GuestPass123")
    staff_headers = _login_headers(client, "staff@staylytics.demo", "StaffPass123")
    mgr_headers = _login_headers(client, "manager@staylytics.demo", "ManagerPass123")

    comp = client.post(
        "/complaints",
        headers=guest_headers,
        json={"room_number": "314", "description": "The AC in my room is not working."},
    ).json()

    sim_resp = client.post(
        "/recovery/simulate",
        headers=staff_headers,
        json={"complaint_id": comp["complaint_id"], "guest_tier": "VIP"},
    )
    assert sim_resp.status_code == 201
    sim = sim_resp.json()
    assert sim["requires_management_approval"] is True
    assert sim["approval_status"] == "Pending Management Approval"

    # Staff cannot approve recovery actions (Manager only)
    staff_approve = client.post(
        "/recovery/approve",
        headers=staff_headers,
        json={
            "recovery_id": sim["recovery_id"],
            "selected_option_id": sim["recommended_option_id"],
            "approved_by": "Staff",
        },
    )
    assert staff_approve.status_code == 403

    approve_resp = client.post(
        "/recovery/approve",
        headers=mgr_headers,
        json={
            "recovery_id": sim["recovery_id"],
            "selected_option_id": sim["recommended_option_id"],
            "approved_by": "General Manager",
            "approval_notes": "Approved for immediate execution.",
        },
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["recovery"]["approval_status"] == "Approved"

    reject_sim = client.post(
        "/recovery/simulate",
        headers=staff_headers,
        json={"complaint_id": comp["complaint_id"]},
    ).json()
    reject_resp = client.post(
        "/recovery/reject",
        headers=mgr_headers,
        json={"recovery_id": reject_sim["recovery_id"], "rejection_notes": "Not suitable."},
    )
    assert reject_resp.status_code == 200
    assert reject_resp.json()["recovery"]["approval_status"] == "Rejected"
    assert client.post(
        "/recovery/reject",
        headers=mgr_headers,
        json={"recovery_id": reject_sim["recovery_id"]},
    ).status_code == 400


def test_dashboard_analytics_endpoints(isolated_client):
    """Test dashboard summary, department performance, and trends endpoints."""
    client, _ = isolated_client
    mgr_headers = _login_headers(client, "manager@staylytics.demo", "ManagerPass123")

    summary = client.get("/dashboard/summary", headers=mgr_headers).json()
    assert summary["total_complaints"] >= 30
    assert summary["sample_complaint_count"] >= 30

    perf = client.get("/dashboard/department-performance", headers=mgr_headers).json()
    assert perf["total_departments"] >= 5

    for gran in ("day", "week", "month"):
        trends = client.get(f"/dashboard/trends?granularity={gran}", headers=mgr_headers).json()
        assert trends["granularity"] == gran
        assert trends["total_periods"] >= 1


def test_additional_endpoints_multipart_feedback_and_sample_distinction(isolated_client):
    """Test health, departments, multipart upload, feedback, reassignment, and sample filtering."""
    client, _ = isolated_client
    guest_headers = _login_headers(client, "guest@staylytics.demo", "GuestPass123")
    staff_headers = _login_headers(client, "staff@staylytics.demo", "StaffPass123")
    mgr_headers = _login_headers(client, "manager@staylytics.demo", "ManagerPass123")

    assert client.get("/health").status_code == 200
    assert client.get("/departments", headers=guest_headers).status_code == 200

    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    multi_resp = client.post(
        "/complaints/submit-with-image",
        headers=guest_headers,
        data={
            "guest_name": "Real Guest",
            "room_number": "211",
            "description": "Dirty towels and stained pillowcase in our room.",
        },
        files={"image": ("towel.png", png_bytes, "image/png")},
    )
    assert multi_resp.status_code == 201
    cid = multi_resp.json()["complaint_id"]
    uploaded_rel = multi_resp.json()["complaint"]["image_path"]
    assert uploaded_rel.startswith("uploads/")
    uploaded_file = Path(__file__).resolve().parent.parent / uploaded_rel
    if uploaded_file.exists():
        uploaded_file.unlink()

    real_only = client.get("/complaints?include_sample=false", headers=staff_headers).json()
    assert real_only["total"] == 0
    real_only = client.get("/complaints?include_sample=false", headers=mgr_headers).json()
    assert real_only["total"] == 1
    assert real_only["complaints"][0]["complaint_id"] == cid

    reassign_resp = client.patch(
        f"/complaints/{cid}/assign",
        headers=mgr_headers,
        json={"department_id": "DEPT-GR", "priority": "High", "notes": "Duty manager review"},
    )
    assert reassign_resp.status_code == 200

    unresolved_feedback = client.post(
        "/complaints/feedback",
        headers=guest_headers,
        json={"complaint_id": cid, "rating": 5},
    )
    assert unresolved_feedback.status_code == 409

    resolve_resp = client.patch(
        f"/complaints/{cid}/status",
        headers=mgr_headers,
        json={"status": "Resolved", "notes": "Guest concern resolved."},
    )
    assert resolve_resp.status_code == 200

    fb_resp = client.post(
        "/complaints/feedback",
        headers=guest_headers,
        json={
            "complaint_id": cid,
            "rating": 5,
            "comments": "Resolved quickly!",
            "resolved_satisfactorily": True,
        },
    )
    assert fb_resp.status_code == 201
    feedback_status = client.get(
        f"/complaints/{cid}/feedback", headers=guest_headers
    )
    assert feedback_status.status_code == 200
    assert feedback_status.json()["feedback"]["rating"] == 5

    assert client.get("/notifications", headers=staff_headers).status_code == 200
    assert client.get("/recovery/actions", headers=staff_headers).status_code == 200
    assert client.get("/auth/users", headers=mgr_headers).status_code == 200
    assert client.get("/auth/users", headers=staff_headers).status_code == 403

    # Verify trained ML metrics endpoint and operations predictions
    metrics_resp = client.get("/ai/metrics", headers=staff_headers)
    assert metrics_resp.status_code == 200
    metrics_data = metrics_resp.json()
    assert metrics_data["dataset_total_samples"] >= 200
    assert metrics_data["models"]["category_classifier"]["test_accuracy"] >= 0.85
    assert client.get("/ai/metrics", headers=guest_headers).status_code == 403

    assert multi_resp.json()["complaint"]["classification_source"] == "local_ml_model"
    assert multi_resp.json()["complaint"]["ml_predictions"] is not None
    assert "predicted_resolution_hours" in multi_resp.json()["complaint"]["ml_predictions"]
    assert "sla_breach_probability" in multi_resp.json()["complaint"]["ml_predictions"]


def test_complaint_specific_ai_is_evidence_linked_and_unavailable_is_explicit(
    isolated_client, monkeypatch
):
    """Verify complaint-scoped AI outputs, evidence validation, and provider error handling."""
    client, store = isolated_client
    guest_headers = _login_headers(client, "guest@staylytics.demo", "GuestPass123")
    staff_headers = _login_headers(client, "staff@staylytics.demo", "StaffPass123")
    created = client.post(
        "/complaints",
        headers=guest_headers,
        json={
            "room_number": "305",
            "description": "The air conditioner blows warm air each night.",
        },
    )
    assert created.status_code == 201
    complaint_id = created.json()["complaint_id"]
    historical_id = "CMP-HISTORY-1"
    store.add_record(
        "complaints.json",
        {
            "complaint_id": historical_id,
            "status": "Resolved",
            "department": "Maintenance Department",
            "department_id": "DEPT-MAINT",
            "description": "A previous room had an air conditioner fault.",
            "room_number": "306",
            "created_at": "2025-01-01T10:00:00+00:00",
            "is_sample_data": False,
        },
        id_field="complaint_id",
    )
    store.add_record(
        "recovery_actions.json",
        {
            "recovery_id": "REC-HISTORY-1",
            "complaint_id": historical_id,
            "approval_status": "Approved",
            "selected_option_id": "OPT-1",
            "options": [
                {
                    "option_id": "OPT-1",
                    "title": "Technician inspection",
                    "description": "Inspect and test the room air conditioner.",
                }
            ],
        },
        id_field="recovery_id",
    )
    store.write_json(
        "complaint_patterns.json",
        {
            "generated_at": "2025-01-01T10:00:00+00:00",
            "clusters": [
                {
                    "pattern_title": "Maintenance temperature issue",
                    "complaint_ids": [complaint_id],
                    "dna_signature": {
                        "primary_category": "Maintenance",
                        "keywords": ["air conditioner", "warm air"],
                    },
                }
            ],
            "embedding_cache": {},
        },
    )

    monkeypatch.setattr(
        complaint_intelligence,
        "get_settings",
        lambda: SimpleNamespace(active_ai_provider=lambda: "openai"),
    )
    monkeypatch.setattr(
        complaint_intelligence_routes,
        "find_similar_complaints",
        lambda **_kwargs: [
            {"complaint_id": historical_id, "similarity_score": 0.91}
        ],
    )
    root_cause_payload = {
        "root_cause_hypothesis": "The equipment fault is not confirmed by historical evidence.",
        "evidence_summary": "Only the guest's current description is available.",
        "supporting_evidence": [
            {
                "complaint_id": complaint_id,
                "evidence": "air conditioner blows warm air",
            }
        ],
        "related_complaint_ids": [historical_id],
        "confidence": "High",
        "investigation_steps": ["Inspect the room unit and record the diagnostic result."],
    }
    recommendation_payload = {
        "recommendations": [
            {
                "title": "Inspect the air conditioner",
                "action_description": "Have a technician inspect the room unit and log the findings.",
                "action_type": "Technical inspection",
                "priority": "High",
                "expected_benefit": "Identifies whether the guest-reported equipment issue is present.",
                "supporting_complaint_ids": [complaint_id],
                "estimated_resolution_hours": None,
                "requires_manager_approval": False,
            },
            {
                "title": "Confirm the room temperature",
                "action_description": "Measure the room temperature after the unit has been inspected.",
                "action_type": "Verification",
                "priority": "Medium",
                "expected_benefit": "Confirms whether the reported comfort issue has been addressed.",
                "supporting_complaint_ids": [complaint_id],
                "estimated_resolution_hours": None,
                "requires_manager_approval": False,
            },
        ]
    }

    generated_prompts = []

    def fake_generate(prompt, _provider):
        generated_prompts.append(prompt)
        return json.dumps(
            root_cause_payload if "root-cause analysis" in prompt else recommendation_payload
        )

    monkeypatch.setattr(complaint_intelligence, "_generate_text", fake_generate)
    root_cause = client.get(
        f"/complaints/{complaint_id}/root-cause", headers=staff_headers
    )
    assert root_cause.status_code == 200, root_cause.text
    assert root_cause.json()["confidence"] == "Medium"
    assert root_cause.json()["supporting_evidence"][0]["complaint_id"] == complaint_id
    assert "Maintenance temperature issue" in generated_prompts[-1]
    assert "Technician inspection" in generated_prompts[-1]

    recommendations = client.get(
        f"/complaints/{complaint_id}/recommendations", headers=staff_headers
    )
    assert recommendations.status_code == 200, recommendations.text
    assert len(recommendations.json()["recommendations"]) == 2
    assert recommendations.json()["recommendations"][0]["estimated_resolution_hours"] is None

    root_cause_payload["supporting_evidence"][0]["evidence"] = "the unit was repaired"
    invalid_evidence = client.get(
        f"/complaints/{complaint_id}/root-cause", headers=staff_headers
    )
    assert invalid_evidence.status_code == 502

    monkeypatch.setattr(
        complaint_intelligence,
        "get_settings",
        lambda: SimpleNamespace(active_ai_provider=lambda: "local_ml"),
    )
    unavailable = client.get(
        f"/complaints/{complaint_id}/recommendations", headers=staff_headers
    )
    assert unavailable.status_code == 503
    assert "configured Gemini or OpenAI provider" in unavailable.json()["detail"]
