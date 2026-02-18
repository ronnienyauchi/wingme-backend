import re
import time
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload

from database import get_db
from auth import get_current_user
from notifications import send_push
import models, schemas

# In-memory typing state: {activity_id: {user_id: (name, timestamp)}}
_typing: dict = {}
TYPING_TTL = 6  # seconds before a typing indicator expires

router = APIRouter(tags=["chat"])


def _get_activity_or_404(activity_id: int, db: Session) -> models.Activity:
    activity = db.query(models.Activity).filter(models.Activity.id == activity_id).first()
    if not activity:
        raise HTTPException(status_code=404, detail="Activity not found")
    return activity


def _assert_chat_access(activity: models.Activity, current_user: models.User, db: Session):
    """Only the host and accepted attendees can access the group chat."""
    if current_user.id == activity.creator_id:
        return  # host always has access
    accepted = db.query(models.WingRequest).filter(
        models.WingRequest.activity_id == activity.id,
        models.WingRequest.requester_id == current_user.id,
        models.WingRequest.status == "accepted",
    ).first()
    if not accepted:
        raise HTTPException(
            status_code=403,
            detail="Only the host and accepted attendees can access the group chat"
        )


@router.get("/activities/{activity_id}/chat", response_model=list[schemas.ChatMessageOut])
def get_chat_messages(
    activity_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    activity = _get_activity_or_404(activity_id, db)
    _assert_chat_access(activity, current_user, db)

    messages = (
        db.query(models.ChatMessage)
        .options(joinedload(models.ChatMessage.sender).joinedload(models.User.photos))
        .filter(models.ChatMessage.activity_id == activity_id)
        .order_by(models.ChatMessage.created_at.asc())
        .limit(200)
        .all()
    )
    return messages


@router.post("/activities/{activity_id}/chat", response_model=schemas.ChatMessageOut, status_code=201)
def send_chat_message(
    activity_id: int,
    payload: schemas.ChatMessageCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    activity = _get_activity_or_404(activity_id, db)
    _assert_chat_access(activity, current_user, db)

    msg = models.ChatMessage(
        activity_id=activity_id,
        sender_id=current_user.id,
        content=payload.content,
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)

    # Re-fetch with sender relationship loaded
    msg = (
        db.query(models.ChatMessage)
        .options(joinedload(models.ChatMessage.sender).joinedload(models.User.photos))
        .filter(models.ChatMessage.id == msg.id)
        .first()
    )

    # Notify all other participants (host + accepted attendees)
    participant_ids = set()
    participant_ids.add(activity.creator_id)
    accepted = db.query(models.WingRequest).filter(
        models.WingRequest.activity_id == activity_id,
        models.WingRequest.status == "accepted",
    ).all()
    for req in accepted:
        participant_ids.add(req.requester_id)
    participant_ids.discard(current_user.id)  # don't notify sender

    for pid in participant_ids:
        participant = db.query(models.User).filter(models.User.id == pid).first()
        if participant and participant.push_token:
            short = payload.content if len(payload.content) <= 60 else payload.content[:57] + "…"
            send_push(
                participant.push_token,
                title=f"💬 {current_user.name}",
                body=short,
                data={"screen": "Chat", "activity_id": activity_id, "activity_title": activity.title},
                channel_id="chat",
            )

    # Clear sender's typing indicator now they sent
    if activity_id in _typing:
        _typing[activity_id].pop(current_user.id, None)

    return msg


@router.post("/activities/{activity_id}/chat/typing", status_code=204)
def set_typing(
    activity_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    activity = _get_activity_or_404(activity_id, db)
    _assert_chat_access(activity, current_user, db)
    if activity_id not in _typing:
        _typing[activity_id] = {}
    _typing[activity_id][current_user.id] = (current_user.name, time.time())


@router.get("/activities/{activity_id}/chat/typing")
def get_typing(
    activity_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    activity = _get_activity_or_404(activity_id, db)
    _assert_chat_access(activity, current_user, db)
    now = time.time()
    bucket = _typing.get(activity_id, {})
    typing_names = [
        name for uid, (name, ts) in bucket.items()
        if uid != current_user.id and now - ts < TYPING_TTL
    ]
    return {"typing": typing_names}
