from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy.orm import Session

from database import get_db
import models, schemas, auth as auth_utils

router = APIRouter(prefix="/auth", tags=["auth"])

# Simple in-memory rate limiting for login attempts
_login_attempts: dict = {}


def check_rate_limit(email: str):
    import time
    now = time.time()
    attempts = _login_attempts.get(email, [])
    # Keep only attempts in the last 15 minutes
    attempts = [t for t in attempts if now - t < 900]
    if len(attempts) >= 5:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Please try again in 15 minutes."
        )
    attempts.append(now)
    _login_attempts[email] = attempts


@router.post("/register", response_model=schemas.TokenResponse, status_code=201)
def register(payload: schemas.RegisterRequest, db: Session = Depends(get_db)):
    existing = db.query(models.User).filter(models.User.email == payload.email.lower()).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    user = models.User(
        email=payload.email.lower(),
        password_hash=auth_utils.hash_password(payload.password),
        name=payload.name,
        age=payload.age,
        bio=payload.bio or "",
        interests=payload.interests or "",
        gender=payload.gender or None,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    access_token = auth_utils.create_access_token({"sub": str(user.id)})
    refresh_token = auth_utils.create_refresh_token({"sub": str(user.id)})
    return schemas.TokenResponse(access_token=access_token, refresh_token=refresh_token)


@router.post("/login", response_model=schemas.TokenResponse)
def login(payload: schemas.LoginRequest, db: Session = Depends(get_db)):
    check_rate_limit(payload.email)

    user = db.query(models.User).filter(models.User.email == payload.email.lower()).first()
    if not user or not auth_utils.verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account suspended")

    # Clear rate limit on success
    _login_attempts.pop(payload.email, None)

    # Track last login time
    from datetime import datetime, timezone
    user.last_login_at = datetime.now(timezone.utc)
    db.commit()

    access_token = auth_utils.create_access_token({"sub": str(user.id)})
    refresh_token = auth_utils.create_refresh_token({"sub": str(user.id)})
    return schemas.TokenResponse(access_token=access_token, refresh_token=refresh_token)


@router.post("/forgot-password", response_model=schemas.MessageResponse)
def forgot_password(payload: schemas.ForgotPasswordRequest, db: Session = Depends(get_db)):
    import secrets
    from datetime import datetime, timezone, timedelta

    user = db.query(models.User).filter(models.User.email == payload.email).first()

    # Always return success — never reveal whether an email is registered (prevents enumeration)
    if not user or not user.is_active:
        return schemas.MessageResponse(message="If that email is registered, a reset code has been sent.")

    token = secrets.token_urlsafe(32)
    user.reset_token = token
    user.reset_token_expiry = datetime.now(timezone.utc) + timedelta(hours=1)
    db.commit()

    # ── EMAIL SENDING PLACEHOLDER ──────────────────────────────────────────────
    # Replace this block with your email provider (SendGrid, Mailgun, etc.)
    #
    # Example with SendGrid:
    #   from sendgrid import SendGridAPIClient
    #   from sendgrid.helpers.mail import Mail
    #   message = Mail(
    #       from_email='noreply@wingme.app',
    #       to_emails=user.email,
    #       subject='Reset your Wing Me password',
    #       html_content=f'<p>Your reset code: <strong>{token}</strong></p><p>Expires in 1 hour.</p>'
    #   )
    #   SendGridAPIClient(os.environ['SENDGRID_API_KEY']).send(message)
    # ──────────────────────────────────────────────────────────────────────────

    # In development: token is printed to server console so you can test without email
    print(f"[DEV] Password reset token for {user.email}: {token}")

    return schemas.MessageResponse(message="If that email is registered, a reset code has been sent.")


@router.post("/reset-password", response_model=schemas.MessageResponse)
def reset_password(payload: schemas.ResetPasswordRequest, db: Session = Depends(get_db)):
    from datetime import datetime, timezone

    user = db.query(models.User).filter(models.User.reset_token == payload.token).first()

    if not user:
        raise HTTPException(status_code=400, detail="Invalid or expired reset code.")

    if user.reset_token_expiry is None or user.reset_token_expiry < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Reset code has expired. Please request a new one.")

    user.password_hash = auth_utils.hash_password(payload.new_password)
    user.reset_token = None
    user.reset_token_expiry = None
    db.commit()

    return schemas.MessageResponse(message="Password updated successfully. You can now log in.")


@router.post("/refresh", response_model=schemas.TokenResponse)
def refresh_token(payload: schemas.RefreshRequest, db: Session = Depends(get_db)):
    from jose import JWTError, jwt
    try:
        data = jwt.decode(payload.refresh_token, auth_utils.SECRET_KEY, algorithms=[auth_utils.ALGORITHM])
        if data.get("type") != "refresh":
            raise HTTPException(status_code=401, detail="Invalid token type")
        user_id = data.get("sub")
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    user = db.query(models.User).filter(models.User.id == int(user_id)).first()
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User not found")

    access_token = auth_utils.create_access_token({"sub": str(user.id)})
    new_refresh = auth_utils.create_refresh_token({"sub": str(user.id)})
    return schemas.TokenResponse(access_token=access_token, refresh_token=new_refresh)
