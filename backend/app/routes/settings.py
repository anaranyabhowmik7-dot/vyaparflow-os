from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.user import User
from app.services.gst_engine import get_shop_by_id, get_state_code

router = APIRouter(prefix="/api/settings", tags=["Shop Profile & Controls"])


class ShopProfileUpdate(BaseModel):
    shop_name: str
    gstin: str
    address: str
    phone: str
    upi_id: str


@router.get("/")
def get_shop_settings(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    shop = get_shop_by_id(db, current_user.shop_id)
    return {
        "id": shop.id,
        "shop_name": shop.shop_name,
        "gstin": shop.gstin,
        "state_code": get_state_code(shop.gstin, "37"),
        "address": shop.address,
        "phone": shop.phone,
        "upi_id": shop.upi_id,
    }


@router.put("/")
def update_shop_settings(
    payload: ShopProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role not in ("OWNER", "MANAGER"):
        raise HTTPException(status_code=403, detail="Only Owner or Manager can update shop settings.")
    shop = get_shop_by_id(db, current_user.shop_id)
    shop.shop_name = payload.shop_name.strip()
    shop.gstin = payload.gstin.strip().upper()
    shop.state_code = get_state_code(shop.gstin, "37")
    shop.address = payload.address.strip()
    shop.phone = payload.phone.strip()
    shop.upi_id = payload.upi_id.strip()
    db.commit()
    db.refresh(shop)
    return {
        "id": shop.id,
        "shop_name": shop.shop_name,
        "gstin": shop.gstin,
        "state_code": shop.state_code,
        "address": shop.address,
        "phone": shop.phone,
        "upi_id": shop.upi_id,
    }
