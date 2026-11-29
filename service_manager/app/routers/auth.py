"""Central portal accounts — `/api/auth/*`. First account becomes the admin.

Email verification (local stub): a new signup is created *unverified* with a
one-time `verify_token`. The "send the link" step is pluggable — in dev the link
is returned + logged (no email provider needed); in production a real sender
(e.g. Firebase) delivers it. Login is blocked until the address is verified.
"""
from __future__ import annotations

import re
import secrets
import threading
import time
from html import escape

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import config, emailer, models, schemas, security
from ..db import get_db
from ..deps import portal_token, require_portal_user

router = APIRouter(tags=["portal-auth"])

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Wrong guesses, per key, inside a sliding window. A password or a 6-digit code
# can be guessed if guessing is free; this makes it slow.
# ponytail: in memory, one process — a restart forgets, which is fine at this scale.
_FAIL_WINDOW = 15 * 60
_fails: dict = {}
_fails_lock = threading.Lock()


def _too_many(key: str, limit: int) -> bool:
    now = time.time()
    with _fails_lock:
        recent = [t for t in _fails.get(key, []) if now - t < _FAIL_WINDOW]
        _fails[key] = recent
        return len(recent) >= limit


def _failed(key: str) -> None:
    with _fails_lock:
        _fails.setdefault(key, []).append(time.time())
        if len(_fails) > 10000:                  # bound the map
            for k in [k for k, v in _fails.items() if not v or time.time() - v[-1] > _FAIL_WINDOW]:
                _fails.pop(k, None)


def _slow_down():
    raise HTTPException(status_code=429, detail="시도가 너무 많습니다. 15분 뒤에 다시 해 보세요.")


def _addr(request: Request) -> str:
    """Who is asking, for the throttles. Behind the server's front proxy every peer is
    the proxy, so the last X-Forwarded-For hop (the one that proxy wrote) is the client.
    # ponytail: one proxy assumed; with none the header is the client's own word, which
    # only lets it spread its guesses — the per-name ceiling in login() still holds."""
    xff = request.headers.get("x-forwarded-for", "")
    return (xff.split(",")[-1].strip() if xff else "") or (request.client.host if request.client else "")


def _verify_url(token: str) -> str:
    return f"{config.BASE_URL}/api/auth/verify?token={token}"


@router.post("/api/auth/login", response_model=schemas.TokenResponse)
def login(payload: schemas.LoginRequest, request: Request, db: Session = Depends(get_db)):
    # Ten wrong guesses from one address; a hundred for the name from anywhere. Counting by
    # name alone let anyone lock an account out with ten bad tries.
    wide = f"login:{(payload.username or '').strip().lower()}"
    key = f"{wide}|{_addr(request)}"
    if _too_many(key, 10) or _too_many(wide, 100):
        _slow_down()
    user = (
        db.query(models.User)
        .filter(models.User.username == payload.username, models.User.is_active == True)  # noqa: E712
        .first()
    )
    if not user or not security.verify_password(payload.password, user.password_hash):
        _failed(key); _failed(wide)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="아이디 또는 비밀번호가 올바르지 않습니다.")
    # Transparently upgrade a legacy (sha256) hash to bcrypt now that we have the
    # plaintext and it verified. One-time, on the account's next login.
    if security.needs_rehash(user.password_hash):
        user.password_hash = security.hash_password(payload.password)
        db.commit()
    if config.EMAIL_VERIFY_REQUIRED and not user.email_verified:
        # Structured 403: the password checked out, so tell the client WHO is
        # pending — the frontend reopens the code-entry screen instead of
        # dead-ending on a "verification required" error (the signup already
        # exists, so re-registering is impossible).
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={
            "code": "verify_required",
            "username": user.username,
            "email": user.email,
        })
    return schemas.TokenResponse(access_token=portal_token(user), user_id=user.id,
                                 username=user.username, role=user.role)


SUPERUSER = "admin"


_LOOPBACK = ("127.0.0.1", "::1", "localhost")
_PROXY_HEADERS = ("x-forwarded-for", "forwarded", "x-real-ip")
_LOCAL_HOST = re.compile(r"(localhost|127\.0\.0\.1|\[::1\])(:\d{1,5})?")


def is_local(request: Request) -> bool:
    """A request from this machine itself, sent by a page of this portal (or no page at all).

    - the peer is loopback, with no proxy in between (a proxy on this host — nginx, a
      tunnel — is loopback too, but adds X-Forwarded-For / Forwarded / X-Real-IP);
    - Host names this machine (localhost / 127.0.0.1 / [::1]), so a DNS-rebound name fails;
    - Origin, when there is one, is that same address, and Sec-Fetch-Site, when there is
      one, is same-origin or none: CORS is open, so without this any web page the user
      opens could POST here and read what comes back."""
    h = request.headers
    peer = request.client.host if request.client else ""
    if peer not in _LOOPBACK or any(h.get(k) for k in _PROXY_HEADERS):
        return False
    host = h.get("host", "")
    if not _LOCAL_HOST.fullmatch(host):
        return False
    origin = h.get("origin")
    if origin is not None and origin.split("://", 1)[-1] != host:
        return False
    return h.get("sec-fetch-site", "none") in ("same-origin", "none")


@router.post("/api/auth/auto", response_model=schemas.TokenResponse)
def auto_admin(request: Request, db: Session = Depends(get_db)):
    """Auto-admin mode (PORTAL_AUTO_ADMIN): sign in as `admin` without a password, but only
    for a request from this machine. Off, or from anywhere else, it is not there (404)."""
    if not config.AUTO_ADMIN or not is_local(request):
        raise HTTPException(status_code=404, detail="Not Found")
    user = db.query(models.User).filter(models.User.username == SUPERUSER, models.User.is_active == True).first()  # noqa: E712
    if not user:
        raise HTTPException(status_code=409, detail="admin 계정이 아직 없습니다. 먼저 설정하세요.")
    return schemas.TokenResponse(access_token=portal_token(user), user_id=user.id,
                                 username=user.username, role=user.role)

_NAME_RE = re.compile(r"[\w.\-]{2,32}")
RESERVED_NAMES = {SUPERUSER, "agent", "all", "everyone", "here", "portal", "system"}


class SetupBody(BaseModel):
    password: str


@router.post("/api/auth/setup", response_model=schemas.TokenResponse)
def setup_superuser(body: SetupBody, db: Session = Depends(get_db)):
    """First run: set the built-in superuser's password and sign in.

    A brand-new portal has no accounts, so instead of "create an account" the cover
    asks for a password for the fixed `admin` superuser (verified, manager). Only
    possible while the portal has ZERO users — afterwards it's an ordinary account
    (change its password in My account)."""
    if db.query(models.User).count() > 0:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="이미 설정된 포털입니다. 로그인하세요.")
    if len(body.password or "") < config.PASSWORD_MIN_LENGTH:
        raise HTTPException(status_code=400,
                            detail=f"비밀번호는 최소 {config.PASSWORD_MIN_LENGTH}자 이상이어야 합니다.")
    from datetime import datetime as _dt
    user = models.User(
        username=SUPERUSER, display_name=SUPERUSER, email=None, role="manager",
        is_active=True, email_verified=True, email_verified_at=_dt.utcnow(),
        password_hash=security.hash_password(body.password),
    )
    db.add(user); db.commit(); db.refresh(user)
    return schemas.TokenResponse(access_token=portal_token(user), user_id=user.id,
                                 username=user.username, role=user.role)


@router.post("/api/auth/register", status_code=status.HTTP_201_CREATED)
def register(payload: schemas.RegisterRequest, request: Request, db: Session = Depends(get_db)):
    from .accounts import clean_display, name_taken
    rk = f"register:{_addr(request)}"          # a class signing up behind one address fits in 30
    if _too_many(rk, 30):
        _slow_down()
    email = (payload.email or "").strip()
    if not _EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="올바른 이메일 주소를 입력하세요.")
    # A name is what others see and @mention: letters, digits, . _ - only, and never one
    # that reads as somebody else (their id or their display name) or as a chat keyword.
    if not _NAME_RE.fullmatch(payload.username or "") or payload.username.lower() in RESERVED_NAMES:
        raise HTTPException(status_code=400, detail="아이디는 글자·숫자·._- 로 2~32자이고, 예약된 이름은 쓸 수 없습니다.")
    if name_taken(db, payload.username):
        raise HTTPException(status_code=400, detail="이미 사용 중인 아이디입니다.")
    payload.display_name = clean_display(db, payload.display_name) or payload.username
    if db.query(models.User).filter(models.User.email == email).first():
        raise HTTPException(status_code=400, detail="이미 사용 중인 이메일입니다.")
    if len(payload.password or "") < config.PASSWORD_MIN_LENGTH:
        raise HTTPException(status_code=400,
            detail=f"비밀번호는 최소 {config.PASSWORD_MIN_LENGTH}자 이상이어야 합니다.")

    first = db.query(models.User).count() == 0
    # Sign-up gating: an allow-listed email domain may register freely; anyone else
    # needs a valid invite code. (The first account — the admin — is exempt.) When
    # Firebase Auth is wired, enforce the same in a `beforeCreate` blocking function.
    code = (getattr(payload, "invite_code", None) or "").strip()
    from .. import settings_store
    allowed = settings_store.signup_domains()
    if not first and allowed:
        domain = email.rsplit("@", 1)[-1].lower()
        from .accounts import code_is_valid
        if domain not in allowed and not (code and code_is_valid(db, code)):
            raise HTTPException(status_code=403,
                detail="허용된 이메일 도메인이 아닙니다. 가입하려면 유효한 초대 코드가 필요합니다.")
    token = f"{secrets.randbelow(1_000_000):06d}"
    # An invite code flagged `no_verify` approves the signup without email verification.
    from .accounts import code_no_verify
    verified = (not config.EMAIL_VERIFY_REQUIRED) or bool(code and code_no_verify(db, code))
    from datetime import datetime as _dt
    user = models.User(
        username=payload.username,
        display_name=payload.display_name or payload.username,
        email=email,
        role="manager" if first else "user",
        is_active=True,
        email_verified=verified,
        email_verified_at=_dt.utcnow() if verified else None,
        verify_token=None if verified else token,
        password_hash=security.hash_password(payload.password),
    )

    if config.EMAIL_VERIFY_REQUIRED and not verified:
        try:
            emailer.send_verification_email(email, token)
        except emailer.EmailDeliveryError as exc:
            print(f"[email-verify] delivery failed for {email}: {exc}", flush=True)
            if not config.EMAIL_VERIFY_DEV_ECHO:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="인증 메일 발송에 실패했습니다. 잠시 후 다시 시도하세요.",
                )

    db.add(user)
    db.commit()
    db.refresh(user)
    _failed(rk)

    # Optional invite code → instant project permission (no admin approval).
    redeemed = None
    code = (getattr(payload, "invite_code", None) or "").strip()
    if code:
        from .accounts import redeem_code
        try:
            redeemed = redeem_code(db, user.id, code)
        except ValueError:
            redeemed = {"error": "유효하지 않은 코드"}

    if verified:
        # Verification disabled or bypassed by a trusted invite code → immediate login.
        return {"verify_required": False, "access_token": portal_token(user),
                "user_id": user.id, "username": user.username, "role": user.role,
                "redeemed": redeemed}

    print(f"[email-verify] sent 6-digit code to {email}", flush=True)
    return {
        "verify_required": True,
        "email": email,
        "username": user.username,
        "message": "인증 메일을 보냈습니다. 메일의 6자리 코드를 입력하세요.",
        # Dev convenience only — omitted once a real sender is wired up.
        "verify_code": token if config.EMAIL_VERIFY_DEV_ECHO else None,
        "redeemed": redeemed,
    }


@router.post("/api/auth/verify-code", response_model=schemas.TokenResponse)
def verify_code(payload: schemas.VerifyCodeRequest, db: Session = Depends(get_db)):
    code = re.sub(r"\D", "", payload.code or "")
    key = f"code:{(payload.username or '').strip().lower()}"
    if _too_many(key, 5):
        _slow_down()
    user = (
        db.query(models.User)
        .filter(
            models.User.username == (payload.username or "").strip(),
            models.User.is_active == True,  # noqa: E712
        )
        .first()
    )
    if not user or user.email_verified or not user.verify_token or not secrets.compare_digest(user.verify_token, code):
        _failed(key)
        raise HTTPException(status_code=400, detail="인증 코드가 올바르지 않습니다.")
    from datetime import datetime as _dt
    user.email_verified = True
    user.email_verified_at = _dt.utcnow()
    user.verify_token = None
    db.commit()
    return schemas.TokenResponse(access_token=portal_token(user), user_id=user.id,
                                 username=user.username, role=user.role)


@router.post("/api/auth/register-cancel")
def register_cancel(payload: schemas.LoginRequest, db: Session = Depends(get_db)):
    """Abandon a signup stuck at email verification: delete the still-unverified
    account so its username/email become free again. Requires the password so a
    third party can't cancel someone's pending signup knowing only the username.
    A verified account is never deletable this way (that's DELETE /api/account)."""
    user = (
        db.query(models.User)
        .filter(models.User.username == (payload.username or "").strip())
        .first()
    )
    if not user or not security.verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="아이디 또는 비밀번호가 올바르지 않습니다.")
    if user.email_verified:
        raise HTTPException(status_code=400, detail="이미 인증이 완료된 계정입니다.")
    # Same cleanup as account deletion — an invite code redeemed at signup may
    # have granted permission/membership rows already.
    db.query(models.ServicePermission).filter(models.ServicePermission.user_id == user.id).delete()
    db.query(models.AccessRequest).filter(models.AccessRequest.user_id == user.id).delete()
    db.query(models.GroupMembership).filter(models.GroupMembership.user_id == user.id).delete()
    db.delete(user)
    db.commit()
    return {"deleted": True}


def _verify_page(title: str, body: str, ok: bool, token: str | None = None) -> str:
    color = "#2f9e44" if ok else "#e03131"
    action = ""
    if token:
        safe_token = escape(token, quote=True)
        action = f"""
  <form method="post" action="/api/auth/verify" style="margin-top:16px">
    <input type="hidden" name="token" value="{safe_token}">
    <button type="submit" style="display:inline-block;padding:8px 18px;
       border:2px solid #14140f;border-radius:8px;background:#ffd23f;color:#14140f;
       text-decoration:none;font-weight:600;cursor:pointer">이메일 인증하기</button>
  </form>"""
    else:
        action = """
  <a href="/projects" style="display:inline-block;margin-top:12px;padding:8px 18px;
     border:2px solid #14140f;border-radius:8px;background:#ffd23f;color:#14140f;
     text-decoration:none;font-weight:600">로그인하러 가기</a>"""
    return f"""<!doctype html><meta charset="utf-8">
<title>{title}</title>
<div style="font:16px/1.6 system-ui,sans-serif;max-width:420px;margin:80px auto;text-align:center">
  <div style="font-size:40px">{'✓' if ok else '✕'}</div>
  <h2 style="color:{color};margin:.3em 0">{title}</h2>
  <p style="color:#555">{body}</p>
  {action}
</div>"""


def _verify_token(token: str, db: Session) -> HTMLResponse:
    # The link's token is looked up across every pending signup, so a guess
    # anywhere counts against one shared budget.
    if _too_many("verify-link", 30):
        _slow_down()
    user = db.query(models.User).filter(models.User.verify_token == token).first() if token else None
    if not user:
        _failed("verify-link")
        return HTMLResponse(_verify_page("인증 링크가 유효하지 않습니다",
                                         "이미 인증되었거나 만료된 링크일 수 있습니다.", False),
                            status_code=400)
    from datetime import datetime as _dt
    user.email_verified = True
    user.email_verified_at = _dt.utcnow()
    user.verify_token = None
    db.commit()
    return HTMLResponse(_verify_page("이메일 인증 완료",
                                     f"{user.username} 계정이 활성화되었습니다. 이제 로그인할 수 있습니다.", True))


@router.get("/api/auth/verify", response_class=HTMLResponse)
def verify_prompt(token: str, db: Session = Depends(get_db)):
    return HTMLResponse(_verify_page("이메일 인증",
                                     "메일 보안 스캐너의 자동 인증을 막기 위해 아래 버튼을 눌러 인증을 완료하세요.",
                                     True, token=token))


@router.post("/api/auth/verify", response_class=HTMLResponse)
def verify_submit(token: str = Form(...), db: Session = Depends(get_db)):
    return _verify_token(token, db)


@router.get("/api/auth/me", response_model=schemas.UserOut)
def me(current_user: models.User = Depends(require_portal_user)):
    return current_user


@router.post("/api/auth/refresh", response_model=schemas.TokenResponse)
def refresh(current_user: models.User = Depends(require_portal_user)):
    """A fresh token for a session still in use. The cover asks every so often
    while it is open, so someone working does not get signed out at the 24-hour
    mark; a session left alone still expires."""
    return schemas.TokenResponse(access_token=portal_token(current_user), user_id=current_user.id,
                                 username=current_user.username, role=current_user.role)


@router.post("/api/auth/logout")
def logout(_: models.User = Depends(require_portal_user)):
    return {"ok": True}
