from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import func

from database import get_db
from auth import get_current_user
import models, schemas

router = APIRouter(tags=["ratings"])


@router.post("/ratings", response_model=schemas.RatingOut, status_code=201)
def create_rating(
    payload: schemas.RatingCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if payload.rated_user_id == current_user.id:
        raise HTTPException(status_code=400, detail="Cannot rate yourself")

    # Verify both users were accepted into the activity
    my_request = db.query(models.WingRequest).filter(
        models.WingRequest.activity_id == payload.activity_id,
        models.WingRequest.requester_id == current_user.id,
        models.WingRequest.status == "accepted"
    ).first()

    # Also allow activity creator to rate attendees
    activity = db.query(models.Activity).filter(models.Activity.id == payload.activity_id).first()
    is_creator = activity and activity.creator_id == current_user.id

    if not my_request and not is_creator:
        raise HTTPException(status_code=403, detail="You must have attended this activity to rate others")

    # Check not already rated
    existing = db.query(models.Rating).filter(
        models.Rating.rater_id == current_user.id,
        models.Rating.rated_user_id == payload.rated_user_id,
        models.Rating.activity_id == payload.activity_id,
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="You already rated this person for this activity")

    rating = models.Rating(
        rater_id=current_user.id,
        rated_user_id=payload.rated_user_id,
        activity_id=payload.activity_id,
        stars=payload.stars,
        comment=payload.comment or "",
    )
    db.add(rating)

    # Update the rated user's average rating and wing score
    rated_user = db.query(models.User).filter(models.User.id == payload.rated_user_id).first()
    if rated_user:
        avg = db.query(func.avg(models.Rating.stars)).filter(
            models.Rating.rated_user_id == payload.rated_user_id
        ).scalar() or payload.stars
        # Wing score = avg_rating * 20 (maps 1-5 stars to 20-100)
        rated_user.wing_score = round(float(avg) * 20, 1)

    db.commit()
    db.refresh(rating)
    return rating


@router.get("/users/{user_id}/ratings", response_model=list[schemas.RatingOut])
def get_user_ratings(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    return db.query(models.Rating).filter(
        models.Rating.rated_user_id == user_id
    ).order_by(models.Rating.created_at.desc()).all()
