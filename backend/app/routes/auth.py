from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import create_access_token, get_current_user, hash_password, verify_password
from app.models.shop import ShopProfile
from app.models.user import User
from app.services.gst_engine import get_shop_by_id, get_state_code

router = APIRouter(prefix="/api/auth", tags=["Authentication & Multi-Tenant Accounts"])


class SignUpRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=150)
    email: EmailStr
    phone: str = Field(..., min_length=6, max_length=20)
    password: str = Field(..., min_length=6, max_length=128)
    shop_name: str = Field(..., min_length=2, max_length=255)
    gstin: str = Field(..., min_length=15, max_length=15)
    address: str = Field(..., min_length=2, max_length=300)
    upi_id: str = Field(..., min_length=3, max_length=120)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class StaffCreateRequest(BaseModel):
    full_name: str = Field(..., min_length=2)
    email: EmailStr
    phone: str | None = None
    password: str = Field(..., min_length=6)
    role: str = "STAFF"


def _auth_payload(user: User, shop: ShopProfile) -> dict:
    token = create_access_token(user.id, shop.id, user.role)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "full_name": user.full_name,
            "email": user.email,
            "phone": user.phone,
            "role": user.role,
            "shop_id": shop.id,
        },
        "shop": {
            "id": shop.id,
            "shop_name": shop.shop_name,
            "gstin": shop.gstin,
            "state_code": shop.state_code,
            "address": shop.address,
            "phone": shop.phone,
            "upi_id": shop.upi_id,
        },
    }


@router.post("/signup", status_code=201)
def signup(payload: SignUpRequest, db: Session = Depends(get_db)):
    email_clean = payload.email.strip().lower()
    if db.query(User).filter(User.email == email_clean).first():
        raise HTTPException(status_code=400, detail="An account with this email already exists.")

    gstin_clean = payload.gstin.strip().upper()
    shop = ShopProfile(
        shop_name=payload.shop_name.strip(),
        gstin=gstin_clean,
        state_code=get_state_code(gstin_clean, "37"),
        address=payload.address.strip(),
        phone=payload.phone.strip(),
        upi_id=payload.upi_id.strip(),
    )
    db.add(shop)
    db.flush()

    user = User(
        shop_id=shop.id,
        full_name=payload.full_name.strip(),
        email=email_clean,
        phone=payload.phone.strip(),
        password_hash=hash_password(payload.password),
        role="OWNER",
    )
    db.add(user)
    db.commit()
    db.refresh(shop)
    db.refresh(user)
    return _auth_payload(user, shop)


@router.post("/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    email_clean = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email_clean).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled.")

    shop = get_shop_by_id(db, user.shop_id)
    return _auth_payload(user, shop)


@router.get("/me")
def get_me(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    shop = get_shop_by_id(db, current_user.shop_id)
    return _auth_payload(current_user, shop)


@router.get("/team")
def list_team_members(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    members = db.query(User).filter(User.shop_id == current_user.shop_id).all()
    return [
        {
            "id": m.id,
            "full_name": m.full_name,
            "email": m.email,
            "phone": m.phone,
            "role": m.role,
            "is_active": m.is_active,
        }
        for m in members
    ]


@router.post("/team", status_code=201)
def add_team_member(
    payload: StaffCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role != "OWNER":
        raise HTTPException(status_code=403, detail="Only the Shop Owner can add staff accounts.")
    email_clean = payload.email.strip().lower()
    if db.query(User).filter(User.email == email_clean).first():
        raise HTTPException(status_code=400, detail="Email already registered.")
    role_clean = payload.role.strip().upper()
    if role_clean not in ("MANAGER", "STAFF"):
        role_clean = "STAFF"
    member = User(
        shop_id=current_user.shop_id,
        full_name=payload.full_name.strip(),
        email=email_clean,
        phone=payload.phone,
        password_hash=hash_password(payload.password),
        role=role_clean,
    )
    db.add(member)
    db.commit()
    db.refresh(member)
    return {"id": member.id, "full_name": member.full_name, "email": member.email, "role": member.role}
