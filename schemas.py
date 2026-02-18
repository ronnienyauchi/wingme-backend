from pydantic import BaseModel, EmailStr, field_validator
from typing import Optional, List
from datetime import datetime


# --- Auth ---

class RegisterRequest(BaseModel):
    email: EmailStr
    password: str
    name: str
    age: int
    bio: Optional[str] = ""
    interests: Optional[str] = ""
    gender: Optional[str] = None

    @field_validator("password")
    @classmethod
    def password_strength(cls, v):
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters")
        return v

    @field_validator("age")
    @classmethod
    def must_be_adult(cls, v):
        if v < 18:
            raise ValueError("You must be 18 or older to use Wing Me")
        return v

    @field_validator("name", "bio", "interests")
    @classmethod
    def sanitize_text(cls, v):
        if v:
            # Strip dangerous HTML/script tags
            import re
            v = re.sub(r"<[^>]+>", "", v)
        return v


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def password_strength(cls, v):
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters")
        return v


class MessageResponse(BaseModel):
    message: str


# --- User Prompts ---

class UserPromptOut(BaseModel):
    id: int
    question: str
    answer: str
    order_index: int

    model_config = {"from_attributes": True}


class UserPromptUpsert(BaseModel):
    prompts: List[dict]  # [{question: str, answer: str}]


# --- User ---

class UserPhotoOut(BaseModel):
    id: int
    photo_url: str
    is_primary: bool
    order_index: int

    model_config = {"from_attributes": True}


class UserOut(BaseModel):
    id: int
    name: str
    age: Optional[int]
    bio: str
    interests: str
    membership_tier: str
    is_vip_verified: bool
    wing_score: float
    pronouns: str = "they/them"
    gender: Optional[str] = None
    trusted_contact_name: Optional[str] = None
    trusted_contact_phone: Optional[str] = None
    photos: List[UserPhotoOut] = []
    prompts: List[UserPromptOut] = []
    created_at: datetime

    model_config = {"from_attributes": True}


class UserUpdateRequest(BaseModel):
    name: Optional[str] = None
    age: Optional[int] = None
    bio: Optional[str] = None
    interests: Optional[str] = None
    pronouns: Optional[str] = None
    gender: Optional[str] = None
    trusted_contact_name: Optional[str] = None
    trusted_contact_phone: Optional[str] = None

    @field_validator("name", "bio", "interests")
    @classmethod
    def sanitize_text(cls, v):
        if v:
            import re
            v = re.sub(r"<[^>]+>", "", v)
        return v

    @field_validator("age")
    @classmethod
    def must_be_adult(cls, v):
        if v is not None and v < 18:
            raise ValueError("Age must be 18 or older")
        return v


# --- Attendees (accepted wing requesters) ---

class AttendeeOut(BaseModel):
    id: int
    name: str
    photos: List[UserPhotoOut] = []
    wing_score: float

    model_config = {"from_attributes": True}


# --- Activity Photos ---

class ActivityPhotoOut(BaseModel):
    id: int
    photo_url: str
    order_index: int

    model_config = {"from_attributes": True}


class ActivityBriefOut(BaseModel):
    """Minimal activity info embedded inside wing request responses."""
    id: int
    title: str
    activity_type: str
    location: str
    date_time: str
    creator_id: int
    creator: "UserOut"

    model_config = {"from_attributes": True}


# --- Activity ---

VALID_ACTIVITY_TYPES = [
    # New broad categories
    "corporate", "social", "cultural", "entertainment", "educational",
    # Legacy values (kept for backward compatibility with existing posts)
    "golf", "sports", "dinner", "movies", "games", "drinks",
    "concerts", "hiking", "brunch", "watch_party", "travel", "other",
]


class ActivityCreate(BaseModel):
    title: str
    activity_type: str
    description: Optional[str] = ""
    location: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    date_time: str
    max_spots: int
    visibility: Optional[str] = "public"
    ghost_hours: Optional[int] = None
    ticket_url: Optional[str] = None
    auto_accept: Optional[bool] = False
    why: Optional[str] = None
    vibe: Optional[str] = None

    @field_validator("activity_type")
    @classmethod
    def valid_type(cls, v):
        if v not in VALID_ACTIVITY_TYPES:
            raise ValueError(f"Invalid activity type. Must be one of: {VALID_ACTIVITY_TYPES}")
        return v

    @field_validator("max_spots")
    @classmethod
    def positive_spots(cls, v):
        if v < 1 or v > 100:
            raise ValueError("Max spots must be between 1 and 100")
        return v

    @field_validator("title", "description", "location")
    @classmethod
    def sanitize_text(cls, v):
        if v:
            import re
            v = re.sub(r"<[^>]+>", "", v)
        return v

    @field_validator("visibility")
    @classmethod
    def valid_visibility(cls, v):
        if v not in ("public", "vip_only"):
            raise ValueError("Visibility must be 'public' or 'vip_only'")
        return v


class ActivityUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    location: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    date_time: Optional[str] = None
    max_spots: Optional[int] = None
    visibility: Optional[str] = None
    ticket_url: Optional[str] = None
    auto_accept: Optional[bool] = None
    why: Optional[str] = None
    vibe: Optional[str] = None

    @field_validator("title", "description", "location")
    @classmethod
    def sanitize_text(cls, v):
        if v:
            import re
            v = re.sub(r"<[^>]+>", "", v)
        return v

    @field_validator("max_spots")
    @classmethod
    def positive_spots(cls, v):
        if v is not None and (v < 1 or v > 100):
            raise ValueError("Max spots must be between 1 and 100")
        return v

    @field_validator("visibility")
    @classmethod
    def valid_visibility(cls, v):
        if v is not None and v not in ("public", "vip_only"):
            raise ValueError("Visibility must be 'public' or 'vip_only'")
        return v


class ActivityOut(BaseModel):
    id: int
    creator_id: int
    creator: UserOut
    title: str
    activity_type: str
    description: str
    location: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    date_time: str
    max_spots: int
    spots_filled: int
    visibility: str
    created_at: datetime
    photos: List[ActivityPhotoOut] = []
    accepted_attendees: List[AttendeeOut] = []
    # Only populated for creator or accepted attendees
    ticket_url: Optional[str] = None
    ticket_image_url: Optional[str] = None
    auto_accept: bool = False
    why: Optional[str] = None
    vibe: Optional[str] = None

    model_config = {"from_attributes": True}


# --- Wing Requests ---

class WingRequestOut(BaseModel):
    id: int
    activity_id: int
    requester_id: int
    requester: UserOut
    activity: Optional[ActivityBriefOut] = None
    status: str
    pitch_video_url: Optional[str]
    pitch_photo_url: Optional[str]
    note: Optional[str] = None
    host_message: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class WingStatusUpdate(BaseModel):
    status: str
    host_message: Optional[str] = None

    @field_validator("status")
    @classmethod
    def valid_status(cls, v):
        if v not in ("accepted", "declined"):
            raise ValueError("Status must be 'accepted' or 'declined'")
        return v


# --- Ratings ---

class RatingCreate(BaseModel):
    rated_user_id: int
    activity_id: int
    stars: int
    comment: Optional[str] = ""

    @field_validator("stars")
    @classmethod
    def valid_stars(cls, v):
        if v < 1 or v > 5:
            raise ValueError("Stars must be between 1 and 5")
        return v

    @field_validator("comment")
    @classmethod
    def sanitize_comment(cls, v):
        if v:
            import re
            v = re.sub(r"<[^>]+>", "", v)
        return v


class RatingOut(BaseModel):
    id: int
    rater_id: int
    rated_user_id: int
    activity_id: int
    stars: int
    comment: str
    created_at: datetime

    model_config = {"from_attributes": True}


# --- Reports ---

class ReportCreate(BaseModel):
    reported_user_id: Optional[int] = None
    reported_activity_id: Optional[int] = None
    reason: str
    details: Optional[str] = ""

    @field_validator("reason", "details")
    @classmethod
    def sanitize_text(cls, v):
        if v:
            import re
            v = re.sub(r"<[^>]+>", "", v)
        return v


# --- Chat ---

class ChatMessageCreate(BaseModel):
    content: str

    @field_validator("content")
    @classmethod
    def sanitize_content(cls, v):
        import re
        v = re.sub(r"<[^>]+>", "", v).strip()
        if not v:
            raise ValueError("Message cannot be empty")
        if len(v) > 1000:
            raise ValueError("Message too long (max 1000 characters)")
        return v


class ChatSenderOut(BaseModel):
    id: int
    name: str
    photos: List[UserPhotoOut] = []

    model_config = {"from_attributes": True}


class ChatMessageOut(BaseModel):
    id: int
    activity_id: int
    sender_id: int
    sender: ChatSenderOut
    content: str
    created_at: datetime

    model_config = {"from_attributes": True}


class PushTokenUpdate(BaseModel):
    push_token: str


# --- Wing Recommendations ---

class WingRecommendationCreate(BaseModel):
    recommended_user_id: int
    message: Optional[str] = None

    @field_validator("message")
    @classmethod
    def sanitize_message(cls, v):
        if v:
            import re
            v = re.sub(r"<[^>]+>", "", v).strip()
        return v


class WingRecommendationOut(BaseModel):
    id: int
    activity_id: int
    recommended_user: UserOut
    recommender: UserOut
    message: Optional[str]
    created_at: datetime

    model_config = {"from_attributes": True}
