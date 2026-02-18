import os
import uuid
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from sqlalchemy.orm import Session

from database import get_db
from auth import get_current_user
from notifications import send_push
import models, schemas

router = APIRouter(tags=["wings"])

UPLOAD_DIR = "uploads"
ALLOWED_VIDEO_TYPES = {"video/mp4", "video/quicktime", "video/webm"}
ALLOWED_PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_VIDEO_SIZE = 50 * 1024 * 1024  # 50MB
MAX_PHOTO_SIZE = 10 * 1024 * 1024  # 10MB


@router.post("/activities/{activity_id}/wing", response_model=schemas.WingRequestOut, status_code=201)
async def wing_activity(
    activity_id: int,
    pitch_video: UploadFile = File(None),
    pitch_photo: UploadFile = File(None),
    note: str = Form(None),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    activity = db.query(models.Activity).filter(models.Activity.id == activity_id).first()
    if not activity:
        raise HTTPException(status_code=404, detail="Activity not found")

    if activity.creator_id == current_user.id:
        raise HTTPException(status_code=400, detail="Cannot wing your own activity")

    if activity.visibility == "vip_only" and current_user.membership_tier != "vip":
        raise HTTPException(status_code=403, detail="VIP membership required")

    existing = db.query(models.WingRequest).filter(
        models.WingRequest.activity_id == activity_id,
        models.WingRequest.requester_id == current_user.id
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="You already winged this activity")

    is_full = activity.spots_filled >= activity.max_spots

    # If auto_accept is on and there's a spot, set status to accepted immediately
    auto_accept = activity.auto_accept and not is_full

    # Handle pitch video upload
    pitch_video_url = None
    if pitch_video and pitch_video.filename:
        if pitch_video.content_type not in ALLOWED_VIDEO_TYPES:
            raise HTTPException(status_code=400, detail="Only MP4, MOV, and WebM videos are allowed")

        contents = await pitch_video.read()
        if len(contents) > MAX_VIDEO_SIZE:
            raise HTTPException(status_code=400, detail="Video must be under 50MB")

        filename = f"{uuid.uuid4()}.mp4"
        filepath = os.path.join(UPLOAD_DIR, filename)
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        with open(filepath, "wb") as f:
            f.write(contents)
        pitch_video_url = f"/uploads/{filename}"

    # Handle pitch photo upload
    pitch_photo_url = None
    if pitch_photo and pitch_photo.filename:
        if pitch_photo.content_type not in ALLOWED_PHOTO_TYPES:
            raise HTTPException(status_code=400, detail="Only JPEG, PNG, and WebP photos are allowed")
        contents = await pitch_photo.read()
        if len(contents) > MAX_PHOTO_SIZE:
            raise HTTPException(status_code=400, detail="Photo must be under 10MB")
        filename = f"{uuid.uuid4()}.jpg"
        filepath = os.path.join(UPLOAD_DIR, filename)
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        with open(filepath, "wb") as f:
            f.write(contents)
        pitch_photo_url = f"/uploads/{filename}"

    initial_status = "waitlisted" if is_full else ("accepted" if auto_accept else "pending")
    # Sanitize note
    clean_note = None
    if note:
        import re
        clean_note = re.sub(r"<[^>]+>", "", note).strip()[:300] or None

    wing_req = models.WingRequest(
        activity_id=activity_id,
        requester_id=current_user.id,
        status=initial_status,
        pitch_video_url=pitch_video_url,
        pitch_photo_url=pitch_photo_url,
        note=clean_note,
    )
    db.add(wing_req)
    if auto_accept:
        activity.spots_filled += 1
    db.commit()
    db.refresh(wing_req)

    # Notify the activity host
    host = db.query(models.User).filter(models.User.id == activity.creator_id).first()
    if host and host.push_token:
        send_push(
            host.push_token,
            title="🔔 New Wing Request",
            body=f"{current_user.name} wants to join '{activity.title}'",
            data={"screen": "Missions", "activity_id": activity_id},
        )

    return wing_req


@router.get("/activities/{activity_id}/wings", response_model=list[schemas.WingRequestOut])
def get_wing_requests(
    activity_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    activity = db.query(models.Activity).filter(models.Activity.id == activity_id).first()
    if not activity:
        raise HTTPException(status_code=404, detail="Activity not found")

    if activity.creator_id != current_user.id:
        raise HTTPException(status_code=403, detail="Only the activity host can view wing requests")

    requests = db.query(models.WingRequest).filter(
        models.WingRequest.activity_id == activity_id
    ).order_by(models.WingRequest.created_at.desc()).all()

    # A1 members see their requests ranked higher
    return requests


@router.patch("/wings/{wing_id}", response_model=schemas.WingRequestOut)
def update_wing_status(
    wing_id: int,
    payload: schemas.WingStatusUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    wing_req = db.query(models.WingRequest).filter(models.WingRequest.id == wing_id).first()
    if not wing_req:
        raise HTTPException(status_code=404, detail="Wing request not found")

    activity = db.query(models.Activity).filter(models.Activity.id == wing_req.activity_id).first()
    if activity.creator_id != current_user.id:
        raise HTTPException(status_code=403, detail="Only the activity host can accept/decline")

    if wing_req.status not in ("pending", "waitlisted"):
        raise HTTPException(status_code=400, detail="Request already processed")

    if payload.status == "accepted" and activity.spots_filled >= activity.max_spots:
        raise HTTPException(status_code=400, detail="Activity is full")

    wing_req.status = payload.status
    if payload.host_message:
        import re
        wing_req.host_message = re.sub(r"<[^>]+>", "", payload.host_message).strip()[:300] or None
    if payload.status == "accepted":
        activity.spots_filled += 1
    elif payload.status == "declined":
        # Spot freed — auto-promote the earliest waitlisted person back to pending
        if activity.spots_filled < activity.max_spots:
            next_waitlisted = db.query(models.WingRequest).filter(
                models.WingRequest.activity_id == wing_req.activity_id,
                models.WingRequest.status == "waitlisted",
            ).order_by(models.WingRequest.created_at.asc()).first()
            if next_waitlisted:
                next_waitlisted.status = "pending"

    db.commit()
    db.refresh(wing_req)

    # Notify the requester
    requester = db.query(models.User).filter(models.User.id == wing_req.requester_id).first()
    if requester and requester.push_token:
        if payload.status == "accepted":
            send_push(
                requester.push_token,
                title="✅ Mission Accepted",
                body=f"You've been cleared to join '{activity.title}'!",
                data={"screen": "Feed", "activity_id": activity.id},
            )
        elif payload.status == "declined":
            send_push(
                requester.push_token,
                title="Wing Request Update",
                body=f"Your request for '{activity.title}' was not accepted.",
                data={"screen": "Feed"},
            )

    return wing_req


@router.get("/users/me/wings", response_model=list[schemas.WingRequestOut])
def my_wing_requests(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    return db.query(models.WingRequest).filter(
        models.WingRequest.requester_id == current_user.id
    ).order_by(models.WingRequest.created_at.desc()).all()


@router.delete("/wings/{wing_id}", status_code=204)
def delete_wing_request(
    wing_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Requester withdraws or removes their own wing request."""
    wing_req = db.query(models.WingRequest).filter(models.WingRequest.id == wing_id).first()
    if not wing_req:
        raise HTTPException(status_code=404, detail="Wing request not found")
    if wing_req.requester_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not your wing request")
    # Free up the spot if they were accepted
    if wing_req.status == "accepted":
        activity = db.query(models.Activity).filter(models.Activity.id == wing_req.activity_id).first()
        if activity and activity.spots_filled > 0:
            activity.spots_filled -= 1
    db.delete(wing_req)
    db.commit()


@router.delete("/activities/{activity_id}/my-wing", status_code=204)
def remove_my_wing_for_activity(
    activity_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Remove self from an attended activity history."""
    wing_req = db.query(models.WingRequest).filter(
        models.WingRequest.activity_id == activity_id,
        models.WingRequest.requester_id == current_user.id,
    ).first()
    if not wing_req:
        raise HTTPException(status_code=404, detail="Wing request not found")
    if wing_req.status == "accepted" :
        activity = db.query(models.Activity).filter(models.Activity.id == activity_id).first()
        if activity and activity.spots_filled > 0:
            activity.spots_filled -= 1
    db.delete(wing_req)
    db.commit()
