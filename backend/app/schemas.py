"""Pydantic schemas for request validation and API responses."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.utils.helpers import sanitize_image_path

UserRole = Literal["guest", "staff", "manager"]
ALLOWED_USER_ROLES: tuple[str, ...] = ("guest", "staff", "manager")

ComplaintCategory = Literal[
    "Housekeeping",
    "Maintenance",
    "Food and Beverage",
    "Front Office",
    "Staff Behavior",
    "Room Service",
    "Security",
    "Other",
]

UrgencyLevel = Literal["Low", "Medium", "High", "Critical"]
SentimentType = Literal["Positive", "Neutral", "Negative", "Frustrated"]
ComplaintStatus = Literal["Submitted", "Assigned", "In Progress", "Resolved", "Closed"]

ALLOWED_CATEGORIES: tuple[str, ...] = (
    "Housekeeping",
    "Maintenance",
    "Food and Beverage",
    "Front Office",
    "Staff Behavior",
    "Room Service",
    "Security",
    "Other",
)

ALLOWED_URGENCIES: tuple[str, ...] = ("Low", "Medium", "High", "Critical")
ALLOWED_SENTIMENTS: tuple[str, ...] = ("Positive", "Neutral", "Negative", "Frustrated")
ALLOWED_STATUSES: tuple[str, ...] = (
    "Submitted",
    "Assigned",
    "In Progress",
    "Resolved",
    "Closed",
)

VALID_STATUS_TRANSITIONS: Dict[str, List[str]] = {
    "Submitted": ["Assigned", "In Progress", "Resolved", "Closed"],
    "Assigned": ["In Progress", "Resolved", "Closed"],
    "In Progress": ["Resolved", "Assigned", "Closed"],
    "Resolved": ["Closed", "In Progress"],
    "Closed": [],
}


class AIClassificationResult(BaseModel):
    """Structured output returned by the complaint classifier."""

    category: ComplaintCategory
    subcategory: str = Field(..., min_length=2, max_length=120)
    sentiment: SentimentType
    urgency: UrgencyLevel
    summary: str = Field(..., min_length=3, max_length=300)
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    source: Literal["local_ml_model", "gemini", "openai", "rule_based_fallback"] = "rule_based_fallback"
    reasoning: Optional[str] = None


class StatusHistoryEntry(BaseModel):
    """Audit trail entry for complaint status changes."""

    status: ComplaintStatus
    timestamp: str
    updated_by: str = "System"
    notes: Optional[str] = None


class DepartmentAssignment(BaseModel):
    """Department assignment details stored with a complaint."""

    department_id: str
    department_name: str
    priority: Literal["Normal", "Elevated", "High", "Immediate"]
    sla_hours: int
    assigned_at: str
    assignment_reason: str
    escalation_required: bool = False


class ComplaintCreate(BaseModel):
    """Request payload for submitting a new guest complaint."""

    guest_name: Optional[str] = Field(default=None, max_length=100)
    room_number: str = Field(..., min_length=1, max_length=30)
    description: str = Field(..., min_length=5, max_length=3000)
    image_path: Optional[str] = Field(default=None, max_length=500)

    @field_validator("room_number")
    @classmethod
    def validate_room_number(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Room number cannot be empty.")
        return cleaned

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 5:
            raise ValueError("Complaint description must be at least 5 characters long.")
        return cleaned

    @field_validator("guest_name")
    @classmethod
    def clean_guest_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("image_path")
    @classmethod
    def check_image_path(cls, value: Optional[str]) -> Optional[str]:
        return sanitize_image_path(value)


class ComplaintRecord(BaseModel):
    """Persisted complaint schema."""

    complaint_id: str
    submitted_by_user_id: Optional[str] = None
    guest_name: Optional[str] = None
    guest_display_name: Optional[str] = None
    room_number: str
    floor: str
    description: str
    image_path: Optional[str] = None
    category: ComplaintCategory
    subcategory: str
    department: str
    department_id: str
    urgency: UrgencyLevel
    sentiment: SentimentType
    summary: str
    status: ComplaintStatus
    priority: str
    classification_source: str = "rule_based_fallback"
    assignment: DepartmentAssignment
    status_history: List[StatusHistoryEntry]
    ml_predictions: Optional[Dict[str, Any]] = None
    is_sample_data: bool = False
    created_at: str
    updated_at: str
    resolved_at: Optional[str] = None


class ComplaintCreateResponse(BaseModel):
    """Response returned after creating a complaint."""

    message: str
    complaint_id: str
    status: ComplaintStatus
    category: ComplaintCategory
    subcategory: str
    department: str
    urgency: UrgencyLevel
    sentiment: SentimentType
    summary: str
    priority: str
    created_at: str
    complaint: ComplaintRecord


class StatusUpdateRequest(BaseModel):
    """Request payload for updating a complaint status."""

    status: ComplaintStatus
    updated_by: str = Field(default="Staff", min_length=1, max_length=80)
    notes: Optional[str] = Field(default=None, max_length=500)


class ComplaintEvidence(BaseModel):
    """A verifiable statement linked to a complaint record."""

    complaint_id: str
    evidence: str = Field(..., min_length=5, max_length=500)


class ComplaintRootCauseAnalysis(BaseModel):
    """Complaint-specific, evidence-backed root-cause response."""

    complaint_id: str
    root_cause_hypothesis: str = Field(..., min_length=10, max_length=1200)
    evidence_summary: str = Field(..., min_length=10, max_length=1200)
    supporting_evidence: List[ComplaintEvidence] = Field(..., min_length=1, max_length=8)
    related_complaint_ids: List[str] = Field(default_factory=list, max_length=5)
    confidence: Literal["Low", "Medium", "High"]
    investigation_steps: List[str] = Field(..., min_length=1, max_length=6)
    analysis_provider: Literal["gemini", "openai"]
    generated_at: str


class ComplaintRecommendation(BaseModel):
    """One actionable recommendation tied to the complaint and its evidence."""

    title: str = Field(..., min_length=4, max_length=120)
    action_description: str = Field(..., min_length=10, max_length=1000)
    action_type: str = Field(..., min_length=2, max_length=80)
    priority: Literal["Low", "Medium", "High"]
    expected_benefit: str = Field(..., min_length=10, max_length=500)
    supporting_complaint_ids: List[str] = Field(..., min_length=1, max_length=5)
    estimated_resolution_hours: Optional[int] = Field(default=None, ge=1, le=720)
    requires_manager_approval: bool


class ComplaintRecommendationSet(BaseModel):
    """Validated list of complaint-specific AI recommendations."""

    complaint_id: str
    recommendations: List[ComplaintRecommendation] = Field(..., min_length=2, max_length=5)
    analysis_provider: Literal["gemini", "openai"]
    generated_at: str


class AssignmentOverrideRequest(BaseModel):
    """Optional manual reassignment payload."""

    department_id: Optional[str] = None
    department_name: Optional[str] = None
    priority: Optional[Literal["Normal", "Elevated", "High", "Immediate"]] = None
    notes: Optional[str] = Field(default=None, max_length=500)


class RecoverySimulateRequest(BaseModel):
    """Request payload for simulating service recovery options."""

    complaint_id: Optional[str] = None
    complaint_description: Optional[str] = None
    room_number: Optional[str] = None
    category: Optional[ComplaintCategory] = None
    urgency: Optional[UrgencyLevel] = None
    guest_tier: Literal["Standard", "VIP", "Loyalty Member"] = "Standard"

    @field_validator("complaint_description")
    @classmethod
    def clean_desc(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class RecoveryApproveRequest(BaseModel):
    """Request payload for management approval of a simulated recovery plan."""

    recovery_id: str
    selected_option_id: str
    approved_by: str = Field(..., min_length=2, max_length=100)
    approval_notes: Optional[str] = Field(default=None, max_length=500)


class RecoveryRejectRequest(BaseModel):
    """Request payload for rejecting a simulated recovery plan."""

    recovery_id: str
    rejection_notes: Optional[str] = Field(default=None, max_length=500)


class FeedbackCreate(BaseModel):
    """Post-resolution guest feedback payload."""

    complaint_id: str
    rating: int = Field(..., ge=1, le=5)
    comments: Optional[str] = Field(default=None, max_length=1000)
    resolved_satisfactorily: bool = True


class StandardErrorResponse(BaseModel):
    """Consistent error envelope."""

    error: str
    detail: Any
    status_code: int


class UserRegisterRequest(BaseModel):
    """Request payload for user registration."""

    full_name: str = Field(..., min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    role: UserRole = "guest"
    room_number: Optional[str] = Field(default=None, max_length=30)
    department: Optional[str] = Field(default=None, max_length=100)
    invite_code: Optional[str] = Field(default=None, max_length=100)

    @field_validator("department")
    @classmethod
    def clean_department(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @model_validator(mode="after")
    def require_staff_department(self) -> "UserRegisterRequest":
        if self.role == "staff" and not self.department:
            raise ValueError("Staff accounts require a department.")
        return self

    @field_validator("full_name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters long.")
        return cleaned

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, value: str) -> str:
        if not any(ch.isalpha() for ch in value) or not any(ch.isdigit() for ch in value):
            raise ValueError("Password must include at least one letter and one number.")
        return value


class UserLoginRequest(BaseModel):
    """Request payload for user login."""

    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class RefreshTokenRequest(BaseModel):
    """Request payload for refreshing an access token."""

    refresh_token: Optional[str] = None


class UserPublic(BaseModel):
    """Sanitized user representation safe for API responses."""

    user_id: str
    full_name: str
    email: EmailStr
    role: UserRole
    room_number: Optional[str] = None
    department: Optional[str] = None
    is_active: bool = True
    is_demo_user: bool = False
    created_at: str


class AuthTokenResponse(BaseModel):
    """Response returned on successful login or registration."""

    message: str
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserPublic
