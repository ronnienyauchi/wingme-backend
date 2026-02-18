from fastapi import APIRouter, Depends, HTTPException, Header
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import List, Optional
from datetime import datetime
from pydantic import BaseModel

from database import get_db
import models

router = APIRouter(prefix="/admin", tags=["admin"])

# ── Admin key — change this in production, load from env var ──────────────────
ADMIN_SECRET = "wingme-admin-2024"


def require_admin(x_admin_key: str = Header(...)):
    if x_admin_key != ADMIN_SECRET:
        raise HTTPException(status_code=403, detail="Invalid admin key")


class AdminUserOut(BaseModel):
    id: int
    name: str
    email: str
    age: Optional[int]
    membership_tier: str
    is_vip_verified: bool
    wing_score: float
    is_active: bool
    is_email_verified: bool
    pronouns: str
    created_at: datetime
    last_login_at: Optional[datetime]
    activity_count: int
    wing_request_count: int

    model_config = {"from_attributes": True}


@router.get("/users", response_model=List[AdminUserOut])
def list_users(
    db: Session = Depends(get_db),
    _: str = Depends(require_admin),
):
    users = db.query(models.User).order_by(models.User.created_at.desc()).all()

    result = []
    for u in users:
        activity_count = db.query(func.count(models.Activity.id)).filter(
            models.Activity.creator_id == u.id
        ).scalar()
        wing_request_count = db.query(func.count(models.WingRequest.id)).filter(
            models.WingRequest.requester_id == u.id
        ).scalar()

        result.append(AdminUserOut(
            id=u.id,
            name=u.name,
            email=u.email,
            age=u.age,
            membership_tier=u.membership_tier,
            is_vip_verified=u.is_vip_verified,
            wing_score=u.wing_score,
            is_active=u.is_active,
            is_email_verified=u.is_email_verified,
            pronouns=u.pronouns or "they/them",
            created_at=u.created_at,
            last_login_at=u.last_login_at,
            activity_count=activity_count or 0,
            wing_request_count=wing_request_count or 0,
        ))

    return result


@router.patch("/users/{user_id}/suspend")
def suspend_user(
    user_id: int,
    db: Session = Depends(get_db),
    _: str = Depends(require_admin),
):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.is_active = False
    db.commit()
    return {"message": f"User {user.name} suspended"}


@router.patch("/users/{user_id}/reactivate")
def reactivate_user(
    user_id: int,
    db: Session = Depends(get_db),
    _: str = Depends(require_admin),
):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.is_active = True
    db.commit()
    return {"message": f"User {user.name} reactivated"}


@router.patch("/users/{user_id}/vip")
def grant_vip(
    user_id: int,
    db: Session = Depends(get_db),
    _: str = Depends(require_admin),
):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.membership_tier = "vip"
    user.is_vip_verified = True
    db.commit()
    return {"message": f"User {user.name} granted VIP"}
