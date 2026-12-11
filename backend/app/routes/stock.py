from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.stock import StockItem, StockMovement
from app.models.user import User

router = APIRouter(prefix="/api/stock", tags=["Stock & Multi-Unit Inventory"])


class StockCreate(BaseModel):
    sku: str = Field(..., min_length=2)
    name: str = Field(..., min_length=2)
    hsn_code: str = "1512"
    gst_rate: float = 5.0
    base_unit: str = "pcs"
    pack_unit: str = "carton"
    units_per_pack: int = Field(default=12, ge=1)
    stock_in_base_units: int = Field(default=0, ge=0)
    reorder_level: int = Field(default=24, ge=0)
    purchase_price: float = Field(default=0.0, ge=0.0)
    wholesale_price: float = Field(default=0.0, ge=0.0)


class StockUpdate(BaseModel):
    name: str | None = None
    hsn_code: str | None = None
    gst_rate: float | None = None
    reorder_level: int | None = None
    purchase_price: float | None = None
    wholesale_price: float | None = None


class StockAdjust(BaseModel):
    change_packs: int = 0
    change_base_units: int = 0
    reason: str = "MANUAL_ADJUST"


def serialize_stock(item: StockItem) -> dict:
    packs = item.stock_in_base_units // item.units_per_pack if item.units_per_pack > 0 else 0
    loose = item.stock_in_base_units % item.units_per_pack if item.units_per_pack > 0 else item.stock_in_base_units
    margin_pct = (
        round(((item.wholesale_price - item.purchase_price) / item.purchase_price) * 100, 1)
        if item.purchase_price > 0
        else 0.0
    )
    return {
        "id": item.id,
        "sku": item.sku,
        "name": item.name,
        "hsn_code": item.hsn_code,
        "gst_rate": item.gst_rate,
        "base_unit": item.base_unit,
        "pack_unit": item.pack_unit,
        "units_per_pack": item.units_per_pack,
        "stock_in_base_units": item.stock_in_base_units,
        "packs_available": packs,
        "loose_units": loose,
        "reorder_level": item.reorder_level,
        "is_low_stock": item.stock_in_base_units <= item.reorder_level,
        "purchase_price": item.purchase_price,
        "wholesale_price": item.wholesale_price,
        "pack_wholesale_price": round(item.wholesale_price * item.units_per_pack, 2),
        "margin_pct": margin_pct,
        "stock_value": round(item.stock_in_base_units * item.purchase_price, 2),
    }


@router.get("/")
def list_stock(
    search: str | None = None,
    low_stock_only: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    items = db.query(StockItem).filter(StockItem.shop_id == current_user.shop_id).order_by(StockItem.name.asc()).all()
    if search and search.strip():
        q = search.strip().lower()
        items = [i for i in items if q in i.name.lower() or q in i.sku.lower() or q in i.hsn_code.lower()]
    if low_stock_only:
        items = [i for i in items if i.stock_in_base_units <= i.reorder_level]
    return [serialize_stock(item) for item in items]


@router.get("/movements")
def list_stock_movements(
    limit: int = 50,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(StockMovement)
        .filter(StockMovement.shop_id == current_user.shop_id)
        .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
        .limit(limit)
        .all()
    )
    prod_map = {p.id: p for p in db.query(StockItem).filter(StockItem.shop_id == current_user.shop_id).all()}
    return [
        {
            "id": m.id,
            "product_id": m.product_id,
            "product_name": prod_map[m.product_id].name if m.product_id in prod_map else "Unknown",
            "sku": prod_map[m.product_id].sku if m.product_id in prod_map else "",
            "base_unit": prod_map[m.product_id].base_unit if m.product_id in prod_map else "pcs",
            "change_qty": m.change_qty,
            "reason": m.reason,
            "reference_invoice_id": m.reference_invoice_id,
            "created_at": m.created_at.isoformat(),
        }
        for m in rows
    ]


@router.post("/", status_code=201)
def create_stock_item(
    payload: StockCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sku_clean = payload.sku.strip().upper()
    if db.query(StockItem).filter(StockItem.shop_id == current_user.shop_id, StockItem.sku == sku_clean).first():
        raise HTTPException(status_code=400, detail="SKU already exists in your shop")
    data = payload.model_dump()
    data["sku"] = sku_clean
    data["shop_id"] = current_user.shop_id
    item = StockItem(**data)
    db.add(item)
    db.flush()
    if item.stock_in_base_units > 0:
        db.add(
            StockMovement(
                shop_id=current_user.shop_id,
                product_id=item.id,
                change_qty=item.stock_in_base_units,
                reason="OPENING_STOCK",
            )
        )
    db.commit()
    db.refresh(item)
    return serialize_stock(item)


@router.put("/{item_id}")
def update_stock_item(
    item_id: int,
    payload: StockUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    item = db.query(StockItem).filter(StockItem.id == item_id, StockItem.shop_id == current_user.shop_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Product not found")
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(item, field, value)
    db.commit()
    db.refresh(item)
    return serialize_stock(item)


@router.post("/{item_id}/adjust")
def adjust_stock(
    item_id: int,
    payload: StockAdjust,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    item = db.query(StockItem).filter(StockItem.id == item_id, StockItem.shop_id == current_user.shop_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Product not found")
    delta = (payload.change_packs * item.units_per_pack) + payload.change_base_units
    if item.stock_in_base_units + delta < 0:
        raise HTTPException(status_code=400, detail="Stock cannot go below zero")
    item.stock_in_base_units += delta
    db.add(
        StockMovement(
            shop_id=current_user.shop_id,
            product_id=item.id,
            change_qty=delta,
            reason=payload.reason,
        )
    )
    db.commit()
    db.refresh(item)
    return serialize_stock(item)
