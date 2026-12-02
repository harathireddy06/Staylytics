"""Authentication and session management API routes."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import get_settings
from app.schemas import (
    AuthTokenResponse,
    RefreshTokenRequest,
    UserLoginRequest,
    UserPublic,
    UserRegisterRequest,
)
from app.services.auth_service import (
    ACCESS_COOKIE_NAME,
    REFRESH_COOKIE_NAME,
    AuthenticationError,
    AuthorizationError,
    DuplicateUserError,
    authenticate_user,
    get_current_user,
    get_optional_user,
    list_users_public,
    logout_session,
    refresh_user_session,
    register_user,
    require_roles,
)
from app.storage.storage_service import StorageError

router = APIRouter(prefix="/auth", tags=["Authentication"])
_bearer = HTTPBearer(auto_error=False)


def _set_auth_cookies(response: Response, tokens: AuthTokenResponse) -> None:
    settings = get_settings()
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=tokens.access_token,
        httponly=True,
        samesite="lax",
        secure=settings.AUTH_COOKIE_SECURE,
        max_age=tokens.expires_in,
        path="/",
    )
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=tokens.refresh_token,
        httponly=True,
        samesite="lax",
        secure=settings.AUTH_COOKIE_SECURE,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path="/auth",
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(key=ACCESS_COOKIE_NAME, path="/")
    response.delete_cookie(key=REFRESH_COOKIE_NAME, path="/auth")


@router.post(
    "/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new guest, staff, or manager account",
)
def register(
    payload: UserRegisterRequest,
    response: Response,
    acting_user: Optional[UserPublic] = Depends(get_optional_user),
):
    """Create a new user account, hash password, and open an authenticated session."""
    try:
        tokens = register_user(payload, acting_user=acting_user)
        _set_auth_cookies(response, tokens)
        return tokens
    except DuplicateUserError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except AuthorizationError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.post(
    "/login",
    response_model=AuthTokenResponse,
    summary="Authenticate user and issue JWT + HttpOnly cookies",
)
def login(payload: UserLoginRequest, response: Response):
    """Verify credentials and issue JWT access + refresh tokens."""
    try:
        tokens = authenticate_user(payload)
        _set_auth_cookies(response, tokens)
        return tokens
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        )
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.post(
    "/refresh",
    response_model=AuthTokenResponse,
    summary="Refresh access token using a valid refresh token",
)
def refresh(
    request: Request,
    response: Response,
    payload: Optional[RefreshTokenRequest] = None,
):
    """Validate and rotate refresh token against server-side session state."""
    token = (payload.refresh_token if payload else None) or request.cookies.get(
        REFRESH_COOKIE_NAME
    )
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token is missing.",
        )
    try:
        tokens = refresh_user_session(token)
        _set_auth_cookies(response, tokens)
        return tokens
    except AuthenticationError as exc:
        _clear_auth_cookies(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        )


@router.post("/logout", summary="Revoke current server-side session and clear cookies")
def logout(
    request: Request,
    response: Response,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
):
    """Invalidate the current session in sessions.json and clear auth cookies."""
    token = (
        credentials.credentials
        if credentials and credentials.credentials
        else request.cookies.get(ACCESS_COOKIE_NAME)
        or request.cookies.get(REFRESH_COOKIE_NAME)
    )
    revoked = logout_session(token)
    _clear_auth_cookies(response)
    return {"message": "Logged out successfully.", "session_revoked": revoked}


@router.get("/me", response_model=UserPublic, summary="Get authenticated user profile")
def get_me(current_user: UserPublic = Depends(get_current_user)):
    """Return the verified user profile for the active session."""
    return current_user


@router.get("/users", summary="List registered users (Manager only)")
def get_users(_manager: UserPublic = Depends(require_roles("manager"))):
    """List user accounts without password hashes (manager access only)."""
    users = list_users_public()
    return {"total": len(users), "users": users}
