from sqlalchemy import Column, Integer, String, Boolean, Float, DateTime, ForeignKey, Text, Enum
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import enum

from database import Base


class MembershipTier(str, enum.Enum):
    free = "free"
    a1 = "a1"
    vip = "vip"


class WingRequestStatus(str, enum.Enum):
    pending = "pending"
    accepted = "accepted"
    declined = "declined"


class ActivityVisibility(str, enum.Enum):
    public = "public"
    vip_only = "vip_only"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    password_hash = Column(String, nullable=False)
    name = Column(String, nullable=False)
    age = Column(Integer)
    bio = Column(Text, default="")
    interests = Column(String, default="")
    membership_tier = Column(String, default=MembershipTier.free)
    is_vip_verified = Column(Boolean, default=False)
    is_email_verified = Column(Boolean, default=False)
    wing_score = Column(Float, default=50.0)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    reset_token = Column(String, nullable=True)
    reset_token_expiry = Column(DateTime(timezone=True), nullable=True)
    push_token = Column(String, nullable=True)
    pronouns = Column(String, default="they/them")
    gender = Column(String, nullable=True)  # man | woman | nonbinary | other
    last_login_at = Column(DateTime(timezone=True), nullable=True)
    trusted_contact_name = Column(String, nullable=True)
    trusted_contact_phone = Column(String, nullable=True)

    photos = relationship("UserPhoto", back_populates="user", cascade="all, delete-orphan")
    prompts = relationship("UserPrompt", back_populates="user", cascade="all, delete-orphan", order_by="UserPrompt.order_index")
    activities = relationship("Activity", back_populates="creator", cascade="all, delete-orphan")
    wing_requests = relationship("WingRequest", foreign_keys="WingRequest.requester_id", back_populates="requester")
    ratings_received = relationship("Rating", foreign_keys="Rating.rated_user_id", back_populates="rated_user")
    ratings_given = relationship("Rating", foreign_keys="Rating.rater_id", back_populates="rater")
    blocked_users = relationship("Block", foreign_keys="Block.blocker_id", back_populates="blocker")


class UserPrompt(Base):
    __tablename__ = "user_prompts"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    question = Column(String, nullable=False)
    answer = Column(Text, nullable=False)
    order_index = Column(Integer, default=0)

    user = relationship("User", back_populates="prompts")


class UserPhoto(Base):
    __tablename__ = "user_photos"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    photo_url = Column(String, nullable=False)
    is_primary = Column(Boolean, default=False)
    order_index = Column(Integer, default=0)

    user = relationship("User", back_populates="photos")


class Activity(Base):
    __tablename__ = "activities"

    id = Column(Integer, primary_key=True, index=True)
    creator_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    title = Column(String, nullable=False)
    activity_type = Column(String, nullable=False)
    description = Column(Text, default="")
    location = Column(String, nullable=False)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    date_time = Column(String, nullable=False)
    max_spots = Column(Integer, nullable=False)
    spots_filled = Column(Integer, default=0)
    visibility = Column(String, default=ActivityVisibility.public)
    ghost_expires_at = Column(DateTime(timezone=True), nullable=True)
    ticket_url = Column(String, nullable=True)
    ticket_image_url = Column(String, nullable=True)
    auto_accept = Column(Boolean, default=False)
    why = Column(String, nullable=True)   # "Why I'm hosting this"
    vibe = Column(String, nullable=True)  # chill | competitive | social | rowdy | professional
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    creator = relationship("User", back_populates="activities")
    wing_requests = relationship("WingRequest", back_populates="activity", cascade="all, delete-orphan")
    photos = relationship("ActivityPhoto", back_populates="activity", cascade="all, delete-orphan", order_by="ActivityPhoto.order_index")


class ActivityPhoto(Base):
    __tablename__ = "activity_photos"

    id = Column(Integer, primary_key=True, index=True)
    activity_id = Column(Integer, ForeignKey("activities.id"), nullable=False)
    photo_url = Column(String, nullable=False)
    order_index = Column(Integer, default=0)

    activity = relationship("Activity", back_populates="photos")


class WingRequest(Base):
    __tablename__ = "wing_requests"

    id = Column(Integer, primary_key=True, index=True)
    activity_id = Column(Integer, ForeignKey("activities.id"), nullable=False)
    requester_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    status = Column(String, default=WingRequestStatus.pending)
    pitch_video_url = Column(String, nullable=True)
    pitch_photo_url = Column(String, nullable=True)
    note = Column(String, nullable=True)
    host_message = Column(String, nullable=True)  # Personal note from host when accepting
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    activity = relationship("Activity", back_populates="wing_requests")
    requester = relationship("User", foreign_keys=[requester_id], back_populates="wing_requests")


class Rating(Base):
    __tablename__ = "ratings"

    id = Column(Integer, primary_key=True, index=True)
    rater_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    rated_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    activity_id = Column(Integer, ForeignKey("activities.id"), nullable=False)
    stars = Column(Integer, nullable=False)
    comment = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    rater = relationship("User", foreign_keys=[rater_id], back_populates="ratings_given")
    rated_user = relationship("User", foreign_keys=[rated_user_id], back_populates="ratings_received")


class Block(Base):
    __tablename__ = "blocks"

    id = Column(Integer, primary_key=True, index=True)
    blocker_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    blocked_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    blocker = relationship("User", foreign_keys=[blocker_id], back_populates="blocked_users")


class Report(Base):
    __tablename__ = "reports"

    id = Column(Integer, primary_key=True, index=True)
    reporter_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    reported_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    reported_activity_id = Column(Integer, ForeignKey("activities.id"), nullable=True)
    reason = Column(String, nullable=False)
    details = Column(Text, default="")
    status = Column(String, default="pending")
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True, index=True)
    activity_id = Column(Integer, ForeignKey("activities.id"), nullable=False)
    sender_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    sender = relationship("User", foreign_keys=[sender_id])
    activity = relationship("Activity")


class WingRecommendation(Base):
    __tablename__ = "wing_recommendations"

    id = Column(Integer, primary_key=True, index=True)
    activity_id = Column(Integer, ForeignKey("activities.id"), nullable=False)
    recommender_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    recommended_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    message = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    activity = relationship("Activity")
    recommender = relationship("User", foreign_keys=[recommender_id])
    recommended_user = relationship("User", foreign_keys=[recommended_user_id])
