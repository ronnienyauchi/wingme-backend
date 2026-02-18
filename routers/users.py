import os
import uuid
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.orm import Session

from database import get_db
from auth import get_current_user
import models, schemas

router = APIRouter(prefix="/users", tags=["users"])

UPLOAD_DIR = "uploads"
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_PHOTO_SIZE = 10 * 1024 * 1024  # 10MB
MAX_PHOTOS = 6


@router.get("/me", response_model=schemas.UserOut)
def get_me(current_user: models.User = Depends(get_current_user)):
    return current_user


@router.post("/me/push-token", status_code=204)
def save_push_token(
    payload: schemas.PushTokenUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    current_user.push_token = payload.push_token
    db.commit()


@router.put("/me", response_model=schemas.UserOut)
def update_me(
    payload: schemas.UserUpdateRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if payload.name is not None:
        current_user.name = payload.name
    if payload.age is not None:
        current_user.age = payload.age
    if payload.bio is not None:
        current_user.bio = payload.bio
    if payload.interests is not None:
        current_user.interests = payload.interests
    if payload.pronouns is not None:
        if payload.pronouns not in ("he/him", "she/her", "they/them"):
            raise HTTPException(status_code=400, detail="Invalid pronouns value")
        current_user.pronouns = payload.pronouns
    if payload.gender is not None:
        if payload.gender not in ("man", "woman", "nonbinary", "other"):
            raise HTTPException(status_code=400, detail="Invalid gender value")
        current_user.gender = payload.gender
    if payload.trusted_contact_name is not None:
        current_user.trusted_contact_name = payload.trusted_contact_name
    if payload.trusted_contact_phone is not None:
        current_user.trusted_contact_phone = payload.trusted_contact_phone
    db.commit()
    db.refresh(current_user)
    return current_user


@router.get("/{user_id}", response_model=schemas.UserOut)
def get_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    # Check if current user has blocked or been blocked by this user
    block = db.query(models.Block).filter(
        ((models.Block.blocker_id == current_user.id) & (models.Block.blocked_id == user_id)) |
        ((models.Block.blocker_id == user_id) & (models.Block.blocked_id == current_user.id))
    ).first()
    if block:
        raise HTTPException(status_code=404, detail="User not found")

    user = db.query(models.User).filter(models.User.id == user_id, models.User.is_active == True).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.put("/me/prompts")
def update_prompts(
    payload: schemas.UserPromptUpsert,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Replace all prompts for the current user (max 3)."""
    prompts = payload.prompts[:3]  # hard cap at 3
    db.query(models.UserPrompt).filter(models.UserPrompt.user_id == current_user.id).delete()
    for i, p in enumerate(prompts):
        q = str(p.get("question", "")).strip()
        a = str(p.get("answer", "")).strip()
        if q and a:
            db.add(models.UserPrompt(user_id=current_user.id, question=q, answer=a, order_index=i))
    db.commit()
    updated = db.query(models.UserPrompt).filter(models.UserPrompt.user_id == current_user.id).order_by(models.UserPrompt.order_index).all()
    return updated


@router.post("/me/photos")
async def upload_photo(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    current_count = db.query(models.UserPhoto).filter(models.UserPhoto.user_id == current_user.id).count()
    if current_count >= MAX_PHOTOS:
        raise HTTPException(
            status_code=400,
            detail=f"Photo limit reached ({MAX_PHOTOS} photos maximum)."
        )

    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(status_code=400, detail="Only JPEG, PNG, and WebP images are allowed")

    contents = await file.read()
    if len(contents) > MAX_PHOTO_SIZE:
        raise HTTPException(status_code=400, detail="Photo must be under 10MB")

    filename = f"{uuid.uuid4()}.jpg"
    filepath = os.path.join(UPLOAD_DIR, filename)
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    with open(filepath, "wb") as f:
        f.write(contents)

    is_primary = current_count == 0
    photo = models.UserPhoto(
        user_id=current_user.id,
        photo_url=f"/uploads/{filename}",
        is_primary=is_primary,
        order_index=current_count,
    )
    db.add(photo)
    db.commit()
    db.refresh(photo)
    return {"id": photo.id, "photo_url": photo.photo_url, "is_primary": photo.is_primary}


@router.delete("/me/photos/{photo_id}")
def delete_photo(
    photo_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    photo = db.query(models.UserPhoto).filter(
        models.UserPhoto.id == photo_id,
        models.UserPhoto.user_id == current_user.id
    ).first()
    if not photo:
        raise HTTPException(status_code=404, detail="Photo not found")

    # Delete file from disk
    filepath = photo.photo_url.lstrip("/")
    if os.path.exists(filepath):
        os.remove(filepath)

    db.delete(photo)
    db.commit()
    return {"detail": "Photo deleted"}


@router.put("/me/photos/{photo_id}/primary")
def set_primary_photo(
    photo_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    # Unset all current primaries
    db.query(models.UserPhoto).filter(models.UserPhoto.user_id == current_user.id).update({"is_primary": False})

    photo = db.query(models.UserPhoto).filter(
        models.UserPhoto.id == photo_id,
        models.UserPhoto.user_id == current_user.id
    ).first()
    if not photo:
        raise HTTPException(status_code=404, detail="Photo not found")

    photo.is_primary = True
    db.commit()
    return {"detail": "Primary photo updated"}


@router.post("/me/block/{user_id}")
def block_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if user_id == current_user.id:
        raise HTTPException(status_code=400, detail="Cannot block yourself")

    existing = db.query(models.Block).filter(
        models.Block.blocker_id == current_user.id,
        models.Block.blocked_id == user_id
    ).first()
    if existing:
        return {"detail": "Already blocked"}

    block = models.Block(blocker_id=current_user.id, blocked_id=user_id)
    db.add(block)
    db.commit()
    return {"detail": "User blocked"}


@router.post("/me/report")
def report(
    payload: schemas.ReportCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    report_obj = models.Report(
        reporter_id=current_user.id,
        reported_user_id=payload.reported_user_id,
        reported_activity_id=payload.reported_activity_id,
        reason=payload.reason,
        details=payload.details or "",
    )
    db.add(report_obj)
    db.commit()
    return {"detail": "Report submitted. Our team will review within 24 hours."}


@router.get("/me/activities", response_model=list[schemas.ActivityOut])
def my_activities(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Activities posted by the current user."""
    return (
        db.query(models.Activity)
        .filter(models.Activity.creator_id == current_user.id)
        .order_by(models.Activity.created_at.desc())
        .all()
    )


@router.get("/me/past-activities", response_model=list[schemas.ActivityOut])
def past_activities(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Activities the current user was accepted to attend."""
    accepted_activity_ids = (
        db.query(models.WingRequest.activity_id)
        .filter(
            models.WingRequest.requester_id == current_user.id,
            models.WingRequest.status == "accepted",
        )
        .subquery()
    )
    return (
        db.query(models.Activity)
        .filter(models.Activity.id.in_(accepted_activity_ids))
        .order_by(models.Activity.created_at.desc())
        .all()
    )


@router.get("/discover", response_model=list[schemas.UserOut])
def discover_users(
    skip: int = 0,
    limit: int = 20,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Browse other active users, excluding self and blocked relationships."""
    blocked_ids = (
        db.query(models.Block.blocked_id)
        .filter(models.Block.blocker_id == current_user.id)
        .subquery()
    )
    blocker_ids = (
        db.query(models.Block.blocker_id)
        .filter(models.Block.blocked_id == current_user.id)
        .subquery()
    )
    return (
        db.query(models.User)
        .filter(
            models.User.id != current_user.id,
            models.User.is_active == True,
            ~models.User.id.in_(blocked_ids),
            ~models.User.id.in_(blocker_ids),
        )
        .order_by(models.User.wing_score.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


@router.get("/{user_id}/past-activities", response_model=list[schemas.ActivityOut])
def user_past_activities(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Public view of activities a user attended (accepted wing requests)."""
    # Check block status
    block = db.query(models.Block).filter(
        ((models.Block.blocker_id == current_user.id) & (models.Block.blocked_id == user_id)) |
        ((models.Block.blocker_id == user_id) & (models.Block.blocked_id == current_user.id))
    ).first()
    if block:
        raise HTTPException(status_code=404, detail="User not found")

    accepted_ids = (
        db.query(models.WingRequest.activity_id)
        .filter(
            models.WingRequest.requester_id == user_id,
            models.WingRequest.status == "accepted",
        )
        .subquery()
    )
    return (
        db.query(models.Activity)
        .filter(models.Activity.id.in_(accepted_ids))
        .order_by(models.Activity.created_at.desc())
        .limit(20)
        .all()
    )


@router.get("/search", response_model=list[schemas.UserOut])
def search_users(
    q: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Search users by name (for wing recommendations)."""
    if not q or len(q.strip()) < 1:
        return []
    blocked_ids = (
        db.query(models.Block.blocked_id)
        .filter(models.Block.blocker_id == current_user.id)
        .subquery()
    )
    blocker_ids = (
        db.query(models.Block.blocker_id)
        .filter(models.Block.blocked_id == current_user.id)
        .subquery()
    )
    return (
        db.query(models.User)
        .filter(
            models.User.id != current_user.id,
            models.User.is_active == True,
            models.User.name.ilike(f"%{q.strip()}%"),
            ~models.User.id.in_(blocked_ids),
            ~models.User.id.in_(blocker_ids),
        )
        .limit(20)
        .all()
    )


@router.delete("/me")
def delete_account(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """GDPR right to erasure — permanently delete all user data."""
    # Delete all photos from disk
    photos = db.query(models.UserPhoto).filter(models.UserPhoto.user_id == current_user.id).all()
    for photo in photos:
        filepath = photo.photo_url.lstrip("/")
        if os.path.exists(filepath):
            os.remove(filepath)

    db.delete(current_user)
    db.commit()
    return {"detail": "Account and all data permanently deleted"}
