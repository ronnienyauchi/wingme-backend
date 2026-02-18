import os
import uuid
import math
from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from sqlalchemy.orm import Session, joinedload
from datetime import datetime, timedelta
from typing import Optional

from database import get_db
from auth import get_current_user
import models, schemas

UPLOAD_DIR = "uploads/activities"
TICKET_DIR = "uploads/tickets"
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(TICKET_DIR, exist_ok=True)
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_TICKET_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".pdf"}
MAX_PHOTOS_PER_ACTIVITY = 8

router = APIRouter(prefix="/activities", tags=["activities"])


def haversine_miles(lat1, lon1, lat2, lon2):
    """Return distance in miles between two lat/lng points."""
    R = 3958.8  # Earth radius in miles
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


@router.post("", response_model=schemas.ActivityOut, status_code=201)
def create_activity(
    payload: schemas.ActivityCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    # Only VIP members can post VIP-only activities
    if payload.visibility == "vip_only" and current_user.membership_tier != "vip":
        raise HTTPException(status_code=403, detail="VIP membership required to post VIP-only activities")

    ghost_expires_at = None
    if payload.ghost_hours:
        ghost_expires_at = datetime.utcnow() + timedelta(hours=payload.ghost_hours)

    activity = models.Activity(
        creator_id=current_user.id,
        title=payload.title,
        activity_type=payload.activity_type,
        description=payload.description or "",
        location=payload.location,
        latitude=payload.latitude,
        longitude=payload.longitude,
        date_time=payload.date_time,
        max_spots=payload.max_spots,
        visibility=payload.visibility or "public",
        ghost_expires_at=ghost_expires_at,
        ticket_url=payload.ticket_url or None,
        auto_accept=payload.auto_accept or False,
        why=payload.why or None,
        vibe=payload.vibe or None,
    )
    db.add(activity)
    db.commit()
    db.refresh(activity)
    return activity


@router.get("", response_model=list[schemas.ActivityOut])
def list_activities(
    activity_type: Optional[str] = Query(None),
    city: Optional[str] = Query(None),
    lat: Optional[float] = Query(None),
    lng: Optional[float] = Query(None),
    radius_miles: Optional[float] = Query(None),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    query = db.query(models.Activity).options(
        joinedload(models.Activity.creator).joinedload(models.User.photos),
        joinedload(models.Activity.photos),
    )

    # Non-VIP users only see public activities
    if current_user.membership_tier != "vip":
        query = query.filter(models.Activity.visibility == "public")

    # Filter by activity type
    if activity_type:
        query = query.filter(models.Activity.activity_type == activity_type)

    # Filter by city (case-insensitive contains)
    if city:
        query = query.filter(models.Activity.location.ilike(f"%{city}%"))

    # Exclude ghost-expired posts
    query = query.filter(
        (models.Activity.ghost_expires_at == None) |
        (models.Activity.ghost_expires_at > datetime.utcnow())
    )

    # Exclude activities from blocked users
    blocked_ids = db.query(models.Block.blocked_id).filter(
        models.Block.blocker_id == current_user.id
    ).subquery()
    blocker_ids = db.query(models.Block.blocker_id).filter(
        models.Block.blocked_id == current_user.id
    ).subquery()
    query = query.filter(
        ~models.Activity.creator_id.in_(blocked_ids),
        ~models.Activity.creator_id.in_(blocker_ids),
    )

    # Only show future activities
    query = query.order_by(models.Activity.created_at.desc())

    activities = query.limit(200).all()

    # Filter by distance if lat/lng/radius provided
    if lat is not None and lng is not None and radius_miles is not None:
        activities = [
            a for a in activities
            if a.latitude is not None and a.longitude is not None
            and haversine_miles(lat, lng, a.latitude, a.longitude) <= radius_miles
        ]

    return activities[:100]


@router.get("/{activity_id}", response_model=schemas.ActivityOut)
def get_activity(
    activity_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    activity = db.query(models.Activity).options(
        joinedload(models.Activity.creator).joinedload(models.User.photos),
        joinedload(models.Activity.photos),
    ).filter(models.Activity.id == activity_id).first()
    if not activity:
        raise HTTPException(status_code=404, detail="Activity not found")

    if activity.visibility == "vip_only" and current_user.membership_tier != "vip":
        raise HTTPException(status_code=403, detail="VIP membership required")

    # Attach accepted attendees (requester profiles of accepted wing requests)
    accepted_reqs = db.query(models.WingRequest).options(
        joinedload(models.WingRequest.requester).joinedload(models.User.photos),
    ).filter(
        models.WingRequest.activity_id == activity_id,
        models.WingRequest.status == "accepted",
    ).all()
    activity.accepted_attendees = [req.requester for req in accepted_reqs]

    # Gate ticket data — only reveal to creator or accepted attendees
    is_creator = activity.creator_id == current_user.id
    accepted_ids = {req.requester_id for req in accepted_reqs}
    is_accepted = current_user.id in accepted_ids
    if not is_creator and not is_accepted:
        activity.ticket_url = None
        activity.ticket_image_url = None

    return activity


@router.patch("/{activity_id}", response_model=schemas.ActivityOut)
def update_activity(
    activity_id: int,
    payload: schemas.ActivityUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    activity = db.query(models.Activity).options(
        joinedload(models.Activity.creator).joinedload(models.User.photos),
        joinedload(models.Activity.photos),
    ).filter(models.Activity.id == activity_id).first()
    if not activity:
        raise HTTPException(status_code=404, detail="Activity not found")
    if activity.creator_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not your activity")
    if payload.visibility == "vip_only" and current_user.membership_tier != "vip":
        raise HTTPException(status_code=403, detail="VIP membership required")

    if payload.title is not None:
        activity.title = payload.title
    if payload.description is not None:
        activity.description = payload.description
    if payload.location is not None:
        activity.location = payload.location
    if payload.latitude is not None:
        activity.latitude = payload.latitude
    if payload.longitude is not None:
        activity.longitude = payload.longitude
    if payload.date_time is not None:
        activity.date_time = payload.date_time
    if payload.max_spots is not None:
        if payload.max_spots < activity.spots_filled:
            raise HTTPException(status_code=400, detail="Max spots cannot be less than spots already filled")
        activity.max_spots = payload.max_spots
    if payload.visibility is not None:
        activity.visibility = payload.visibility
    if payload.ticket_url is not None:
        activity.ticket_url = payload.ticket_url or None
    if payload.auto_accept is not None:
        activity.auto_accept = payload.auto_accept

    db.commit()
    db.refresh(activity)

    # Attach accepted attendees for the response
    accepted_reqs = db.query(models.WingRequest).filter(
        models.WingRequest.activity_id == activity_id,
        models.WingRequest.status == "accepted",
    ).all()
    activity.accepted_attendees = [req.requester for req in accepted_reqs]
    return activity


@router.delete("/{activity_id}")
def delete_activity(
    activity_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    activity = db.query(models.Activity).filter(models.Activity.id == activity_id).first()
    if not activity:
        raise HTTPException(status_code=404, detail="Activity not found")
    if activity.creator_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not your activity")

    db.delete(activity)
    db.commit()
    return {"detail": "Activity deleted"}


@router.post("/{activity_id}/photos", response_model=schemas.ActivityPhotoOut, status_code=201)
async def upload_activity_photo(
    activity_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    activity = db.query(models.Activity).filter(models.Activity.id == activity_id).first()
    if not activity:
        raise HTTPException(status_code=404, detail="Activity not found")
    if activity.creator_id != current_user.id:
        raise HTTPException(status_code=403, detail="Only the activity creator can add photos")

    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Only jpg, jpeg, png, and webp images are allowed")

    current_count = db.query(models.ActivityPhoto).filter(
        models.ActivityPhoto.activity_id == activity_id
    ).count()
    if current_count >= MAX_PHOTOS_PER_ACTIVITY:
        raise HTTPException(status_code=400, detail=f"Maximum {MAX_PHOTOS_PER_ACTIVITY} photos per activity")

    contents = await file.read()
    if len(contents) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Photo must be under 10MB")

    filename = f"{uuid.uuid4()}{ext}"
    file_path = os.path.join(UPLOAD_DIR, filename)
    with open(file_path, "wb") as f:
        f.write(contents)

    photo = models.ActivityPhoto(
        activity_id=activity_id,
        photo_url=f"/uploads/activities/{filename}",
        order_index=current_count,
    )
    db.add(photo)
    db.commit()
    db.refresh(photo)
    return photo


@router.delete("/{activity_id}/photos/{photo_id}")
def delete_activity_photo(
    activity_id: int,
    photo_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    activity = db.query(models.Activity).filter(models.Activity.id == activity_id).first()
    if not activity:
        raise HTTPException(status_code=404, detail="Activity not found")
    if activity.creator_id != current_user.id:
        raise HTTPException(status_code=403, detail="Only the activity creator can remove photos")

    photo = db.query(models.ActivityPhoto).filter(
        models.ActivityPhoto.id == photo_id,
        models.ActivityPhoto.activity_id == activity_id,
    ).first()
    if not photo:
        raise HTTPException(status_code=404, detail="Photo not found")

    # Remove file from disk
    local_path = photo.photo_url.lstrip("/")
    if os.path.exists(local_path):
        os.remove(local_path)

    db.delete(photo)
    db.commit()
    return {"detail": "Photo deleted"}


@router.post("/{activity_id}/ticket-image", status_code=200)
async def upload_ticket_image(
    activity_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Upload a ticket image/PDF for an activity. Only the creator can upload. Only revealed to accepted attendees."""
    activity = db.query(models.Activity).filter(models.Activity.id == activity_id).first()
    if not activity:
        raise HTTPException(status_code=404, detail="Activity not found")
    if activity.creator_id != current_user.id:
        raise HTTPException(status_code=403, detail="Only the activity creator can upload a ticket")

    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED_TICKET_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Only jpg, jpeg, png, webp, or pdf files allowed")

    contents = await file.read()
    if len(contents) > 20 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Ticket file must be under 20MB")

    # Delete old ticket file if present
    if activity.ticket_image_url:
        old_path = activity.ticket_image_url.lstrip("/")
        if os.path.exists(old_path):
            os.remove(old_path)

    filename = f"{uuid.uuid4()}{ext}"
    file_path = os.path.join(TICKET_DIR, filename)
    with open(file_path, "wb") as f:
        f.write(contents)

    activity.ticket_image_url = f"/uploads/tickets/{filename}"
    db.commit()
    return {"ticket_image_url": activity.ticket_image_url}


@router.post("/{activity_id}/recommend", response_model=schemas.WingRecommendationOut, status_code=201)
def recommend_user(
    activity_id: int,
    payload: schemas.WingRecommendationCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Recommend someone to the activity poster."""
    activity = db.query(models.Activity).filter(models.Activity.id == activity_id).first()
    if not activity:
        raise HTTPException(status_code=404, detail="Activity not found")

    if payload.recommended_user_id == current_user.id:
        raise HTTPException(status_code=400, detail="You cannot recommend yourself")

    recommended = db.query(models.User).filter(
        models.User.id == payload.recommended_user_id,
        models.User.is_active == True,
    ).first()
    if not recommended:
        raise HTTPException(status_code=404, detail="User not found")

    existing = db.query(models.WingRecommendation).filter(
        models.WingRecommendation.activity_id == activity_id,
        models.WingRecommendation.recommender_id == current_user.id,
        models.WingRecommendation.recommended_user_id == payload.recommended_user_id,
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="You already recommended this person for this activity")

    rec = models.WingRecommendation(
        activity_id=activity_id,
        recommender_id=current_user.id,
        recommended_user_id=payload.recommended_user_id,
        message=payload.message,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return rec


@router.get("/{activity_id}/recommendations", response_model=list[schemas.WingRecommendationOut])
def get_recommendations(
    activity_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Activity creator sees who was recommended for their activity."""
    activity = db.query(models.Activity).filter(models.Activity.id == activity_id).first()
    if not activity:
        raise HTTPException(status_code=404, detail="Activity not found")
    if activity.creator_id != current_user.id:
        raise HTTPException(status_code=403, detail="Only the activity creator can view recommendations")

    return (
        db.query(models.WingRecommendation)
        .filter(models.WingRecommendation.activity_id == activity_id)
        .order_by(models.WingRecommendation.created_at.desc())
        .all()
    )
