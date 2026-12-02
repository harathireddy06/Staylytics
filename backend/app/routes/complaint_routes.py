"""Guest complaint submission, image upload, sample seeding, and feedback routes."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from app.schemas import (
    ComplaintCreate,
    ComplaintCreateResponse,
    FeedbackCreate,
    UserPublic,
)
from app.services.auth_service import require_roles
from app.services.complaint_service import (
    ComplaintAccessDeniedError,
    ComplaintNotFoundError,
    get_complaint,
    seed_sample_complaints,
    submit_complaint,
)
from app.storage.storage_service import StorageError, get_storage_service
from app.utils.helpers import generate_id, utc_now_iso, validate_and_save_image

router = APIRouter(tags=["Complaints"])


@router.post(
    "/complaints",
    response_model=ComplaintCreateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a new guest complaint",
)
def create_complaint(
    payload: ComplaintCreate,
    current_user: UserPublic = Depends(require_roles("guest")),
):
    """Validate, AI-classify, auto-assign, and store a new guest complaint."""
    try:
        effective_payload = payload
        if not payload.guest_name and current_user.role == "guest":
            effective_payload = payload.model_copy(
                update={"guest_name": current_user.full_name}
            )
        record = submit_complaint(
            effective_payload,
            submitted_by_user_id=current_user.user_id,
        )
        return ComplaintCreateResponse(
            message="Complaint submitted, classified, and assigned successfully.",
            complaint_id=record.complaint_id,
            status=record.status,
            category=record.category,
            subcategory=record.subcategory,
            department=record.department,
            urgency=record.urgency,
            sentiment=record.sentiment,
            summary=record.summary,
            priority=record.priority,
            created_at=record.created_at,
            complaint=record,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.post(
    "/complaints/upload-image",
    status_code=status.HTTP_201_CREATED,
    summary="Upload and validate a complaint image",
)
async def upload_complaint_image(
    file: UploadFile = File(...),
    _current_user: UserPublic = Depends(require_roles("guest")),
):
    """Validate uploaded image type, signature, and file size, then store locally."""
    try:
        content = await file.read()
        saved_path, size_bytes = validate_and_save_image(
            filename=file.filename,
            content_type=file.content_type,
            content=content,
        )
        return {
            "message": "Image uploaded successfully.",
            "image_path": saved_path,
            "size_bytes": size_bytes,
        }
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except OSError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to save uploaded image: {exc}",
        )


@router.post(
    "/complaints/submit-with-image",
    response_model=ComplaintCreateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a complaint with an optional multipart image file",
)
async def create_complaint_with_image(
    room_number: str = Form(...),
    description: str = Form(...),
    guest_name: Optional[str] = Form(default=None),
    image: Optional[UploadFile] = File(default=None),
    current_user: UserPublic = Depends(require_roles("guest")),
):
    """Accept multipart form data containing complaint fields and an optional image."""
    saved_image_path: Optional[str] = None
    if image is not None and image.filename:
        try:
            content = await image.read()
            saved_image_path, _ = validate_and_save_image(
                filename=image.filename,
                content_type=image.content_type,
                content=content,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    try:
        resolved_name = guest_name or (
            current_user.full_name if current_user.role == "guest" else None
        )
        payload = ComplaintCreate(
            guest_name=resolved_name,
            room_number=room_number,
            description=description,
            image_path=saved_image_path,
        )
        record = submit_complaint(
            payload,
            submitted_by_user_id=current_user.user_id,
        )
        return ComplaintCreateResponse(
            message="Complaint submitted, classified, and assigned successfully.",
            complaint_id=record.complaint_id,
            status=record.status,
            category=record.category,
            subcategory=record.subcategory,
            department=record.department,
            urgency=record.urgency,
            sentiment=record.sentiment,
            summary=record.summary,
            priority=record.priority,
            created_at=record.created_at,
            complaint=record,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.post(
    "/complaints/seed-sample",
    status_code=status.HTTP_200_OK,
    summary="Load sample hackathon complaints into local storage (Manager only)",
)
def seed_samples(
    force: bool = True,
    _manager: UserPublic = Depends(require_roles("manager")),
):
    """Populate complaints.json with sample dataset records marked is_sample_data=true."""
    try:
        added_count = seed_sample_complaints(force=force)
        return {
            "message": f"Loaded {added_count} sample complaints.",
            "added_count": added_count,
        }
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.post(
    "/complaints/feedback",
    status_code=status.HTTP_201_CREATED,
    summary="Submit guest satisfaction feedback for a complaint",
)
def submit_feedback(
    payload: FeedbackCreate,
    current_user: UserPublic = Depends(require_roles("guest")),
):
    """Store post-resolution guest feedback in feedback.json."""
    try:
        complaint = get_complaint(
            payload.complaint_id,
            owner_user_id=current_user.user_id,
        )
        if complaint.get("status") not in ("Resolved", "Closed"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Feedback can be submitted after the complaint is resolved or closed.",
            )
        store = get_storage_service()
        existing = store.get_all_records("feedback.json")
        if any(
            item.get("complaint_id") == payload.complaint_id
            and item.get("submitted_by_user_id") == current_user.user_id
            for item in existing
            if isinstance(item, dict)
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Feedback has already been submitted for this complaint.",
            )
        existing_ids = {f.get("feedback_id") for f in existing if isinstance(f, dict)}
        fb_record = {
            "feedback_id": generate_id("FB", existing_ids),
            "complaint_id": payload.complaint_id,
            "submitted_by_user_id": current_user.user_id,
            "rating": payload.rating,
            "comments": payload.comments,
            "resolved_satisfactorily": payload.resolved_satisfactorily,
            "created_at": utc_now_iso(),
        }
        store.add_record("feedback.json", fb_record, id_field="feedback_id")
        return {"message": "Feedback recorded.", "feedback": fb_record}
    except ComplaintNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ComplaintAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.get(
    "/complaints/{complaint_id}/feedback",
    summary="Get the signed-in guest's feedback for a complaint",
)
def get_my_feedback(
    complaint_id: str,
    current_user: UserPublic = Depends(require_roles("guest")),
):
    """Return existing feedback without exposing another guest's response."""
    try:
        get_complaint(complaint_id, owner_user_id=current_user.user_id)
        store = get_storage_service()
        feedback = next(
            (
                item
                for item in store.get_all_records("feedback.json")
                if isinstance(item, dict)
                and item.get("complaint_id") == complaint_id
                and item.get("submitted_by_user_id") == current_user.user_id
            ),
            None,
        )
        return {"feedback": feedback}
    except ComplaintNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ComplaintAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))
