"""Server-side authentication, session management, and RBAC dependencies."""

from __future__ import annotations

import hmac
from typing import Any, Callable, Dict, List, Optional, Tuple

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import get_settings
from app.services.assignment_service import list_departments
from app.schemas import (
    AuthTokenResponse,
    UserLoginRequest,
    UserPublic,
    UserRegisterRequest,
)
from app.storage.storage_service import StorageService, get_storage_service
from app.utils.helpers import generate_id, utc_now_iso
from app.utils.security import (
    TokenValidationError,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)

ACCESS_COOKIE_NAME = "staylytics_access_token"
REFRESH_COOKIE_NAME = "staylytics_refresh_token"

_bearer_scheme = HTTPBearer(auto_error=False)


class AuthenticationError(Exception):
    """Raised when credentials or session tokens are invalid."""


class AuthorizationError(Exception):
    """Raised when a user lacks required role or invite authorization."""


class DuplicateUserError(Exception):
    """Raised when registering an email that already exists."""


def _to_public_user(user: Dict[str, Any]) -> UserPublic:
    return UserPublic(
        user_id=user["user_id"],
        full_name=user["full_name"],
        email=user["email"],
        role=user["role"],
        room_number=user.get("room_number"),
        department=user.get("department"),
        is_active=user.get("is_active", True),
        is_demo_user=user.get("is_demo_user", False),
        created_at=user["created_at"],
    )


def _find_user_by_email(email: str, storage: StorageService) -> Optional[Dict[str, Any]]:
    normalized = email.strip().lower()
    for user in storage.get_all_records("users.json"):
        if isinstance(user, dict) and user.get("email", "").lower() == normalized:
            return user
    return None


def _issue_session_tokens(
    user: Dict[str, Any],
    storage: StorageService,
    message: str,
) -> AuthTokenResponse:
    sessions = storage.get_all_records("sessions.json")
    existing_sids = {s.get("session_id") for s in sessions if isinstance(s, dict)}
    session_id = generate_id("SES", existing_sids)

    access_token, expires_in = create_access_token(
        user_id=user["user_id"],
        email=user["email"],
        role=user["role"],
        session_id=session_id,
    )
    refresh_token, refresh_jti, refresh_exp = create_refresh_token(
        user_id=user["user_id"],
        session_id=session_id,
    )

    session_record = {
        "session_id": session_id,
        "user_id": user["user_id"],
        "role": user["role"],
        "refresh_jti": refresh_jti,
        "revoked": False,
        "created_at": utc_now_iso(),
        "expires_at": refresh_exp,
        "revoked_at": None,
    }
    storage.add_record("sessions.json", session_record, id_field="session_id")

    return AuthTokenResponse(
        message=message,
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=expires_in,
        user=_to_public_user(user),
    )


def register_user(
    payload: UserRegisterRequest,
    storage: Optional[StorageService] = None,
    acting_user: Optional[UserPublic] = None,
) -> AuthTokenResponse:
    """Register a new user with bcrypt password hashing and role-elevation protection."""
    store = storage or get_storage_service()
    settings = get_settings()
    normalized_email = payload.email.strip().lower()

    if _find_user_by_email(normalized_email, store):
        raise DuplicateUserError(f"An account with email '{normalized_email}' already exists.")

    requested_role = payload.role
    if requested_role == "staff":
        department = (payload.department or "").casefold()
        configured_departments = list_departments(storage=store)
        if not any(
            department
            in {
                str(item.get("department_name") or "").casefold(),
                str(item.get("department_id") or "").casefold(),
            }
            for item in configured_departments
        ):
            raise ValueError("Staff department must match a configured department.")
        is_manager = acting_user is not None and acting_user.role == "manager"
        valid_invite = bool(
            settings.STAFF_INVITE_CODE
            and payload.invite_code
            and hmac.compare_digest(payload.invite_code.strip(), settings.STAFF_INVITE_CODE)
        )
        if not (is_manager or valid_invite):
            raise AuthorizationError(
                "Creating a staff account requires a valid staff invite code or manager approval."
            )
    elif requested_role == "manager":
        is_manager = acting_user is not None and acting_user.role == "manager"
        valid_invite = bool(
            settings.MANAGER_INVITE_CODE
            and payload.invite_code
            and hmac.compare_digest(payload.invite_code.strip(), settings.MANAGER_INVITE_CODE)
        )
        if not (is_manager or valid_invite):
            raise AuthorizationError(
                "Creating a manager account requires a valid manager invite code or existing manager."
            )

    users = store.get_all_records("users.json")
    existing_uids = {u.get("user_id") for u in users if isinstance(u, dict)}
    user_id = generate_id("USR", existing_uids)
    now_iso = utc_now_iso()

    user_record = {
        "user_id": user_id,
        "full_name": payload.full_name,
        "email": normalized_email,
        "password_hash": hash_password(payload.password),
        "role": requested_role,
        "room_number": payload.room_number.strip() if payload.room_number else None,
        "department": payload.department.strip() if payload.department else None,
        "is_active": True,
        "is_demo_user": False,
        "created_at": now_iso,
        "updated_at": now_iso,
    }
    store.add_record("users.json", user_record, id_field="user_id")
    return _issue_session_tokens(user_record, store, message="Registration successful.")


def authenticate_user(
    payload: UserLoginRequest,
    storage: Optional[StorageService] = None,
) -> AuthTokenResponse:
    """Verify email/password and open a new server-side session."""
    store = storage or get_storage_service()
    user = _find_user_by_email(payload.email, store)
    if not user or not verify_password(payload.password, user.get("password_hash", "")):
        raise AuthenticationError("Invalid email or password.")
    if not user.get("is_active", True):
        raise AuthenticationError("This user account has been deactivated.")

    return _issue_session_tokens(user, store, message="Login successful.")


def refresh_user_session(
    refresh_token: str,
    storage: Optional[StorageService] = None,
) -> AuthTokenResponse:
    """Validate and rotate a refresh token against the server-side session store."""
    store = storage or get_storage_service()
    try:
        claims = decode_token(refresh_token, expected_type="refresh")
    except TokenValidationError as exc:
        raise AuthenticationError(str(exc)) from exc

    session_id = claims["sid"]
    user_id = claims["sub"]
    token_jti = claims.get("jti")

    session = store.get_record_by_id("sessions.json", session_id, id_field="session_id")
    if not session:
        raise AuthenticationError("Session not found.")
    if session.get("revoked"):
        raise AuthenticationError("Session has been revoked. Please log in again.")
    if session.get("user_id") != user_id or session.get("refresh_jti") != token_jti:
        # Possible token replay; revoke session defensively
        store.update_record(
            "sessions.json",
            session_id,
            {"revoked": True, "revoked_at": utc_now_iso()},
            id_field="session_id",
        )
        raise AuthenticationError("Refresh token is no longer valid.")

    user = store.get_record_by_id("users.json", user_id, id_field="user_id")
    if not user or not user.get("is_active", True):
        raise AuthenticationError("User account is inactive or missing.")

    access_token, expires_in = create_access_token(
        user_id=user["user_id"],
        email=user["email"],
        role=user["role"],
        session_id=session_id,
    )
    new_refresh_token, new_jti, new_exp = create_refresh_token(
        user_id=user["user_id"],
        session_id=session_id,
    )
    store.update_record(
        "sessions.json",
        session_id,
        {"refresh_jti": new_jti, "expires_at": new_exp},
        id_field="session_id",
    )

    return AuthTokenResponse(
        message="Session refreshed.",
        access_token=access_token,
        refresh_token=new_refresh_token,
        token_type="bearer",
        expires_in=expires_in,
        user=_to_public_user(user),
    )


def logout_session(
    token: Optional[str],
    storage: Optional[StorageService] = None,
) -> bool:
    """Revoke the active server-side session associated with an access or refresh token."""
    if not token:
        return False
    store = storage or get_storage_service()
    session_id = None
    for token_type in ("access", "refresh"):
        try:
            claims = decode_token(token, expected_type=token_type)
            session_id = claims.get("sid")
            break
        except TokenValidationError:
            continue

    if not session_id:
        return False

    updated = store.update_record(
        "sessions.json",
        session_id,
        {"revoked": True, "revoked_at": utc_now_iso()},
        id_field="session_id",
    )
    return updated is not None


def verify_access_token(
    token: str,
    storage: Optional[StorageService] = None,
) -> Tuple[UserPublic, str]:
    """Validate an access token and its server-side session, returning (UserPublic, session_id)."""
    store = storage or get_storage_service()
    try:
        claims = decode_token(token, expected_type="access")
    except TokenValidationError as exc:
        raise AuthenticationError(str(exc)) from exc

    session_id = claims["sid"]
    user_id = claims["sub"]
    session = store.get_record_by_id("sessions.json", session_id, id_field="session_id")
    if not session or session.get("revoked"):
        raise AuthenticationError("Session has expired or been logged out.")

    user = store.get_record_by_id("users.json", user_id, id_field="user_id")
    if not user or not user.get("is_active", True):
        raise AuthenticationError("User account not found or inactive.")

    return _to_public_user(user), session_id


def list_users_public(storage: Optional[StorageService] = None) -> List[UserPublic]:
    """Return all users without password hashes."""
    store = storage or get_storage_service()
    return [_to_public_user(u) for u in store.get_all_records("users.json") if isinstance(u, dict)]


def seed_default_users(storage: Optional[StorageService] = None) -> int:
    """Seed demo Guest, Staff, and Manager accounts if users.json is empty."""
    store = storage or get_storage_service()
    existing = store.get_all_records("users.json")
    if existing:
        return 0

    now_iso = utc_now_iso()
    demo_accounts = [
        {
            "user_id": "USR-DEMO-GUEST",
            "full_name": "Aarav Mehta (Demo Guest)",
            "email": "guest@staylytics.demo",
            "password_hash": hash_password("GuestPass123"),
            "role": "guest",
            "room_number": "305",
            "department": None,
            "is_active": True,
            "is_demo_user": True,
            "created_at": now_iso,
            "updated_at": now_iso,
        },
        {
            "user_id": "USR-DEMO-STAFF",
            "full_name": "Engineering Lead (Demo Staff)",
            "email": "staff@staylytics.demo",
            "password_hash": hash_password("StaffPass123"),
            "role": "staff",
            "room_number": None,
            "department": "Maintenance Department",
            "is_active": True,
            "is_demo_user": True,
            "created_at": now_iso,
            "updated_at": now_iso,
        },
        {
            "user_id": "USR-DEMO-MGR",
            "full_name": "General Manager (Demo Admin)",
            "email": "manager@staylytics.demo",
            "password_hash": hash_password("ManagerPass123"),
            "role": "manager",
            "room_number": None,
            "department": "Executive Management",
            "is_active": True,
            "is_demo_user": True,
            "created_at": now_iso,
            "updated_at": now_iso,
        },
    ]
    store.write_json("users.json", demo_accounts)
    return len(demo_accounts)


def _extract_token(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials],
) -> Optional[str]:
    if credentials and credentials.scheme.lower() == "bearer" and credentials.credentials:
        return credentials.credentials.strip()
    cookie_token = request.cookies.get(ACCESS_COOKIE_NAME)
    if cookie_token:
        return cookie_token.strip()
    return None


def get_current_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
) -> UserPublic:
    """FastAPI dependency enforcing valid server-side authentication."""
    token = _extract_token(request, credentials)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please log in.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        user, _ = verify_access_token(token)
        return user
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        )


def get_optional_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
) -> Optional[UserPublic]:
    """FastAPI dependency returning authenticated user if present, else None."""
    token = _extract_token(request, credentials)
    if not token:
        return None
    try:
        user, _ = verify_access_token(token)
        return user
    except AuthenticationError:
        return None


def require_roles(*allowed_roles: str) -> Callable[[UserPublic], UserPublic]:
    """FastAPI dependency factory enforcing role-based access control."""

    def _dependency(current_user: UserPublic = Depends(get_current_user)) -> UserPublic:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Access denied for role '{current_user.role}'. "
                    f"Required role: {', '.join(allowed_roles)}."
                ),
            )
        return current_user

    return _dependency
