import csv
import io
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.invoice import Invoice
from app.models.ledger import LedgerEntry
from app.models.party import Party
from app.models.user import User
from app.routes.parties import build_whatsapp_reminder_url, compute_party_balance
from app.services.gst_engine import get_shop_by_id

router = APIRouter(prefix="/api/ledger", tags=["Khata Ledger & Credit Ageing"])


class PaymentRecord(BaseModel):
    party_id: int
    amount: float = Field(..., gt=0.0)
    payment_mode: str = "UPI"
    notes: str | None = None


class ManualLedgerEntry(BaseModel):
    party_id: int
    entry_type: str = Field(..., pattern="^(DEBIT|CREDIT)$")
    amount: float = Field(..., gt=0.0)
    payment_mode: str = "MANUAL"
    notes: str | None = None


@router.get("/")
def list_ledger_entries(
    party_id: int | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(LedgerEntry).filter(LedgerEntry.shop_id == current_user.shop_id)
    if party_id:
        query = query.filter(LedgerEntry.party_id == party_id)
    entries = query.order_by(LedgerEntry.created_at.desc(), LedgerEntry.id.desc()).limit(100).all()
    party_map = {p.id: p for p in db.query(Party).filter(Party.shop_id == current_user.shop_id).all()}
    return [
        {
            "id": e.id,
            "party_id": e.party_id,
            "party_name": party_map[e.party_id].name if e.party_id in party_map else "Unknown",
            "party_type": party_map[e.party_id].party_type if e.party_id in party_map else "",
            "invoice_id": e.invoice_id,
            "entry_type": e.entry_type,
            "amount": e.amount,
            "payment_mode": e.payment_mode,
            "notes": e.notes,
            "created_at": e.created_at.isoformat(),
        }
        for e in entries
    ]


@router.post("/manual", status_code=201)
def create_manual_entry(
    payload: ManualLedgerEntry,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    party = db.query(Party).filter(Party.id == payload.party_id, Party.shop_id == current_user.shop_id).first()
    if not party:
        raise HTTPException(status_code=404, detail="Party not found")
    entry = LedgerEntry(
        shop_id=current_user.shop_id,
        party_id=party.id,
        entry_type=payload.entry_type.upper(),
        amount=payload.amount,
        payment_mode=payload.payment_mode.upper(),
        notes=payload.notes or "Manual Khata entry",
    )
    db.add(entry)
    db.commit()
    return {"message": "Manual ledger entry saved", "new_balance": compute_party_balance(db, party)}


@router.post("/payment", status_code=201)
def record_payment(
    payload: PaymentRecord,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    party = db.query(Party).filter(Party.id == payload.party_id, Party.shop_id == current_user.shop_id).first()
    if not party:
        raise HTTPException(status_code=404, detail="Party not found")

    entry_type = "CREDIT" if party.party_type == "CUSTOMER" else "DEBIT"
    entry = LedgerEntry(
        shop_id=current_user.shop_id,
        party_id=party.id,
        entry_type=entry_type,
        amount=payload.amount,
        payment_mode=payload.payment_mode.strip().upper(),
        notes=payload.notes or f"Payment settled via {payload.payment_mode.upper()}",
    )
    db.add(entry)

    remaining = payload.amount
    unpaid_invoices = (
        db.query(Invoice)
        .filter(Invoice.party_id == party.id, Invoice.shop_id == current_user.shop_id, Invoice.status != "PAID")
        .order_by(Invoice.created_at.asc())
        .all()
    )
    for inv in unpaid_invoices:
        if remaining <= 0:
            break
        due = round(inv.grand_total - inv.amount_paid, 2)
        applied = min(remaining, due)
        inv.amount_paid = round(inv.amount_paid + applied, 2)
        remaining = round(remaining - applied, 2)
        inv.status = "PAID" if inv.amount_paid >= inv.grand_total else "PARTIAL"

    db.commit()
    new_balance = compute_party_balance(db, party)
    return {
        "message": "Payment recorded successfully",
        "party_id": party.id,
        "party_name": party.name,
        "new_balance": new_balance,
    }


@router.get("/export/csv")
def export_ledger_csv(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    entries = (
        db.query(LedgerEntry)
        .filter(LedgerEntry.shop_id == current_user.shop_id)
        .order_by(LedgerEntry.id.desc())
        .all()
    )
    party_map = {p.id: p for p in db.query(Party).filter(Party.shop_id == current_user.shop_id).all()}
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Date", "Party Name", "Party Type", "Entry Type", "Amount", "Payment Mode", "Notes"])
    for e in entries:
        p = party_map.get(e.party_id)
        writer.writerow([
            e.created_at.strftime("%Y-%m-%d %H:%M"),
            p.name if p else "Unknown",
            p.party_type if p else "",
            e.entry_type,
            f"{e.amount:.2f}",
            e.payment_mode,
            e.notes or "",
        ])
    out.seek(0)
    return StreamingResponse(
        iter([out.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="vyaparflow_khata_ledger.csv"'},
    )


def compute_credit_ageing(db: Session, shop_id: int) -> dict:
    shop = get_shop_by_id(db, shop_id)
    now = datetime.now(timezone.utc)
    buckets = {"0_30_days": 0.0, "31_60_days": 0.0, "60_plus_days": 0.0}
    overdue_customers = []

    customers = db.query(Party).filter(Party.shop_id == shop_id, Party.party_type == "CUSTOMER").all()
    for cust in customers:
        balance = compute_party_balance(db, cust)
        if balance <= 0:
            continue
        unpaid = (
            db.query(Invoice)
            .filter(
                Invoice.party_id == cust.id,
                Invoice.shop_id == shop_id,
                Invoice.status != "PAID",
                Invoice.invoice_type == "SALE",
            )
            .order_by(Invoice.created_at.asc())
            .all()
        )
        oldest_days = 0
        for inv in unpaid:
            created = inv.created_at
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            days = max((now - created).days, 0)
            oldest_days = max(oldest_days, days)
            due = max(round(inv.grand_total - inv.amount_paid, 2), 0.0)
            if days <= 30:
                buckets["0_30_days"] = round(buckets["0_30_days"] + due, 2)
            elif days <= 60:
                buckets["31_60_days"] = round(buckets["31_60_days"] + due, 2)
            else:
                buckets["60_plus_days"] = round(buckets["60_plus_days"] + due, 2)

        overdue_customers.append(
            {
                "party_id": cust.id,
                "name": cust.name,
                "phone": cust.phone,
                "balance_due": balance,
                "oldest_due_days": oldest_days,
                "risk_level": "HIGH" if oldest_days > 60 else ("MEDIUM" if oldest_days > 30 else "NORMAL"),
                "whatsapp_url": build_whatsapp_reminder_url(cust, balance, shop.shop_name, shop.upi_id),
            }
        )

    overdue_customers.sort(key=lambda x: x["oldest_due_days"], reverse=True)
    return {"buckets": buckets, "customers": overdue_customers}


@router.get("/ageing")
def credit_ageing_report(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return compute_credit_ageing(db, current_user.shop_id)
