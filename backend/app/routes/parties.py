from datetime import datetime, timezone
from urllib.parse import quote
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.invoice import Invoice
from app.models.ledger import LedgerEntry
from app.models.party import Party
from app.models.user import User
from app.services.gst_engine import get_shop_by_id

router = APIRouter(prefix="/api/parties", tags=["Parties (Customers & Agencies)"])


class PartyCreate(BaseModel):
    name: str = Field(..., min_length=2)
    party_type: str = "CUSTOMER"
    phone: str = Field(..., min_length=6)
    gstin: str | None = None
    state_code: str = "37"
    address: str | None = None
    opening_balance: float = Field(default=0.0, ge=0.0)
    credit_limit: float = Field(default=100000.0, ge=0.0)
    credit_days: int = Field(default=30, ge=0)


def compute_party_balance(db: Session, party: Party) -> float:
    entries = db.query(LedgerEntry).filter(LedgerEntry.party_id == party.id).all()
    debits = sum(e.amount for e in entries if e.entry_type == "DEBIT")
    credits = sum(e.amount for e in entries if e.entry_type == "CREDIT")
    if party.party_type == "CUSTOMER":
        return round(party.opening_balance + debits - credits, 2)
    return round(party.opening_balance + credits - debits, 2)


def compute_oldest_unpaid_days(db: Session, party_id: int) -> int:
    oldest = (
        db.query(Invoice)
        .filter(Invoice.party_id == party_id, Invoice.status != "PAID")
        .order_by(Invoice.created_at.asc())
        .first()
    )
    if not oldest:
        return 0
    created = oldest.created_at
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return max((datetime.now(timezone.utc) - created).days, 0)


def build_whatsapp_reminder_url(party: Party, balance: float, shop_name: str, upi_id: str) -> str:
    clean_phone = "".join(ch for ch in party.phone if ch.isdigit())
    msg = (
        f"Namaste {party.name}, reminder from {shop_name}: "
        f"Your pending wholesale balance is Rs {balance:,.2f}. "
        f"Please pay via UPI ID {upi_id}. Thank you!"
    )
    return f"https://wa.me/{clean_phone}?text={quote(msg)}"


def serialize_party(db: Session, p: Party, shop_name: str, upi_id: str) -> dict:
    balance = compute_party_balance(db, p)
    age_days = compute_oldest_unpaid_days(db, p.id) if balance > 0 else 0
    return {
        "id": p.id,
        "name": p.name,
        "party_type": p.party_type,
        "phone": p.phone,
        "gstin": p.gstin,
        "state_code": p.state_code,
        "address": p.address,
        "opening_balance": p.opening_balance,
        "credit_limit": p.credit_limit,
        "credit_days": p.credit_days,
        "net_balance": balance,
        "oldest_due_days": age_days,
        "credit_utilization_pct": round((balance / p.credit_limit) * 100, 1) if p.credit_limit > 0 else 0.0,
        "whatsapp_url": build_whatsapp_reminder_url(p, balance, shop_name, upi_id) if balance > 0 else None,
    }


@router.get("/")
def list_parties(
    party_type: str | None = None,
    search: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    shop = get_shop_by_id(db, current_user.shop_id)
    query = db.query(Party).filter(Party.shop_id == current_user.shop_id)
    if party_type:
        query = query.filter(Party.party_type == party_type.strip().upper())
    parties = query.order_by(Party.name.asc()).all()
    if search and search.strip():
        q = search.strip().lower()
        parties = [
            p for p in parties
            if q in p.name.lower() or q in p.phone.lower() or (p.gstin and q in p.gstin.lower())
        ]
    return [serialize_party(db, p, shop.shop_name, shop.upi_id) for p in parties]


@router.post("/", status_code=201)
def create_party(
    payload: PartyCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ptype = payload.party_type.strip().upper()
    if ptype not in ("CUSTOMER", "AGENCY"):
        raise HTTPException(status_code=400, detail="party_type must be CUSTOMER or AGENCY")

    state_code = payload.state_code
    gstin_clean = payload.gstin.strip().upper() if payload.gstin and payload.gstin.strip() else None
    if gstin_clean and len(gstin_clean) >= 2 and gstin_clean[:2].isdigit():
        state_code = gstin_clean[:2]

    party = Party(
        shop_id=current_user.shop_id,
        name=payload.name.strip(),
        party_type=ptype,
        phone=payload.phone.strip(),
        gstin=gstin_clean,
        state_code=state_code,
        address=payload.address.strip() if payload.address else None,
        opening_balance=payload.opening_balance,
        credit_limit=payload.credit_limit,
        credit_days=payload.credit_days,
    )
    db.add(party)
    db.commit()
    db.refresh(party)
    shop = get_shop_by_id(db, current_user.shop_id)
    return serialize_party(db, party, shop.shop_name, shop.upi_id)


@router.get("/{party_id}/statement")
def get_party_statement(
    party_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    party = db.query(Party).filter(Party.id == party_id, Party.shop_id == current_user.shop_id).first()
    if not party:
        raise HTTPException(status_code=404, detail="Party not found")

    shop = get_shop_by_id(db, current_user.shop_id)
    entries = (
        db.query(LedgerEntry)
        .filter(LedgerEntry.party_id == party.id, LedgerEntry.shop_id == current_user.shop_id)
        .order_by(LedgerEntry.created_at.asc(), LedgerEntry.id.asc())
        .all()
    )
    invoices = (
        db.query(Invoice)
        .filter(Invoice.party_id == party.id, Invoice.shop_id == current_user.shop_id)
        .order_by(Invoice.created_at.desc())
        .all()
    )

    running = party.opening_balance
    timeline = []
    for e in entries:
        if party.party_type == "CUSTOMER":
            running = round(running + (e.amount if e.entry_type == "DEBIT" else -e.amount), 2)
        else:
            running = round(running + (e.amount if e.entry_type == "CREDIT" else -e.amount), 2)
        timeline.append(
            {
                "id": e.id,
                "date": e.created_at.isoformat(),
                "entry_type": e.entry_type,
                "amount": e.amount,
                "payment_mode": e.payment_mode,
                "notes": e.notes,
                "running_balance": running,
            }
        )

    return {
        "party": serialize_party(db, party, shop.shop_name, shop.upi_id),
        "timeline": list(reversed(timeline)),
        "invoices": [
            {
                "id": inv.id,
                "invoice_number": inv.invoice_number,
                "invoice_type": inv.invoice_type,
                "grand_total": inv.grand_total,
                "amount_paid": inv.amount_paid,
                "balance_due": max(round(inv.grand_total - inv.amount_paid, 2), 0.0),
                "status": inv.status,
                "created_at": inv.created_at.isoformat(),
                "pdf_url": f"/api/invoice/{inv.id}/pdf",
                "print_url": f"/api/invoice/{inv.id}/print",
            }
            for inv in invoices
        ],
    }
