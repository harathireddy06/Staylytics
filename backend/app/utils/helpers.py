"""Shared utility functions for IDs, timestamps, room parsing, privacy, and uploads."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional, Tuple

from app.config import UPLOADS_DIR, get_settings

ALLOWED_MIME_TYPES = {
    "image/jpeg",
    "image/jpg",
    "image/png",
    "image/webp",
}


def utc_now() -> datetime:
    """Return current UTC datetime."""
    return datetime.now(timezone.utc)


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return utc_now().isoformat().replace("+00:00", "Z")


def parse_iso_datetime(value: str) -> datetime:
    """Parse an ISO-8601 timestamp string into an aware UTC datetime."""
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def generate_id(prefix: str, existing_ids: Optional[Iterable[str]] = None) -> str:
    """Generate a unique identifier with the given prefix."""
    existing = set(existing_ids or ())
    date_part = utc_now().strftime("%Y%m%d")
    for _ in range(10):
        short_hex = uuid.uuid4().hex[:6].upper()
        candidate = f"{prefix}-{date_part}-{short_hex}"
        if candidate not in existing:
            return candidate
    return f"{prefix}-{uuid.uuid4().hex[:10].upper()}"


def generate_complaint_id(existing_ids: Optional[Iterable[str]] = None) -> str:
    """Generate a unique complaint ID."""
    return generate_id("CMP", existing_ids)


def extract_floor_from_room(room_number: str) -> str:
    """Infer hotel floor label from a room number or area name."""
    cleaned = (room_number or "").strip()
    digits_match = re.search(r"(\d+)", cleaned)
    if not digits_match:
        return "Common Area"
    num_str = digits_match.group(1)
    if len(num_str) <= 2:
        return "Floor 1"
    if len(num_str) == 3:
        return f"Floor {num_str[0]}"
    return f"Floor {num_str[:-2]}"


def mask_guest_name(guest_name: Optional[str]) -> Optional[str]:
    """Mask guest name to avoid unnecessary PII exposure in analytics/list views."""
    if not guest_name or not guest_name.strip():
        return None
    parts = guest_name.strip().split()
    masked_parts = []
    for part in parts:
        if len(part) <= 1:
            masked_parts.append("*")
        else:
            masked_parts.append(part[0] + "*" * min(len(part) - 1, 4))
    return " ".join(masked_parts)


def sanitize_image_path(image_path: Optional[str]) -> Optional[str]:
    """Validate and normalize a provided image path, rejecting traversal attempts."""
    if image_path is None:
        return None
    cleaned = image_path.strip()
    if not cleaned:
        return None
    if ".." in Path(cleaned).parts:
        raise ValueError("Invalid image_path: path traversal is not allowed.")
    ext = Path(cleaned).suffix.lower()
    settings = get_settings()
    if ext and ext not in settings.allowed_extensions_set:
        raise ValueError(
            f"Unsupported image extension '{ext}'. Allowed: {sorted(settings.allowed_extensions_set)}"
        )
    return cleaned


def _has_valid_image_magic_bytes(content: bytes, ext: str) -> bool:
    """Verify basic image file signature bytes to prevent spoofed file uploads."""
    if len(content) < 12:
        return False
    if ext in {".jpg", ".jpeg"}:
        return content.startswith(b"\xff\xd8\xff")
    if ext == ".png":
        return content.startswith(b"\x89PNG\r\n\x1a\n")
    if ext == ".webp":
        return content[:4] == b"RIFF" and content[8:12] == b"WEBP"
    return False


def validate_and_save_image(
    filename: Optional[str],
    content_type: Optional[str],
    content: bytes,
    uploads_dir: Optional[Path] = None,
) -> Tuple[str, int]:
    """Validate uploaded image type, signature, and size, then store safely."""
    settings = get_settings()
    if not filename:
        raise ValueError("Uploaded file must have a filename.")

    ext = Path(filename).suffix.lower()
    if ext not in settings.allowed_extensions_set:
        raise ValueError(
            f"Invalid image file type '{ext}'. Allowed types: {', '.join(sorted(settings.allowed_extensions_set))}"
        )

    if content_type and content_type.lower() not in ALLOWED_MIME_TYPES:
        raise ValueError(
            f"Invalid MIME type '{content_type}'. Allowed: {', '.join(sorted(ALLOWED_MIME_TYPES))}"
        )

    size_bytes = len(content)
    if size_bytes == 0:
        raise ValueError("Uploaded image file is empty.")
    if size_bytes > settings.max_image_bytes:
        raise ValueError(
            f"Image file exceeds maximum allowed size of {settings.MAX_IMAGE_SIZE_MB} MB."
        )

    if not _has_valid_image_magic_bytes(content, ext):
        raise ValueError("Uploaded file content does not match a valid JPEG, PNG, or WEBP image.")

    target_dir = uploads_dir or UPLOADS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_name = f"{uuid.uuid4().hex}{ext}"
    dest = target_dir / safe_name
    dest.write_bytes(content)
    return f"uploads/{safe_name}", size_bytes


def hours_between(start_iso: str, end_iso: str) -> float:
    """Compute non-negative elapsed hours between two ISO-8601 timestamps."""
    start = parse_iso_datetime(start_iso)
    end = parse_iso_datetime(end_iso)
    diff_seconds = max(0.0, (end - start).total_seconds())
    return round(diff_seconds / 3600.0, 2)
