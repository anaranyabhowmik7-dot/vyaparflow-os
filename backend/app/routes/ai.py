from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.invoice import Invoice
from app.models.party import Party
from app.models.stock import StockItem
from app.models.user import User
from app.routes.invoice import InvoiceCreate, InvoiceItemInput, create_invoice
from app.routes.parties import compute_party_balance
from app.services.ai_scanner import parse_agency_bill_bytes, parse_voice_order_text

router = APIRouter(prefix="/api/ai", tags=["AI Automation (Snap-to-Stock, Voice & Business Copilot)"])


class VoiceOrderRequest(BaseModel):
    transcript: str


class AssistantQueryRequest(BaseModel):
    question: str


class ScannedItemConfirm(BaseModel):
    sku: str
    name: str
    hsn_code: str = "1512"
    gst_rate: float = 5.0
    qty_packs: int
    units_per_pack: int = 12
    purchase_price_per_unit: float


class ConfirmScannedBillRequest(BaseModel):
    agency_name: str
    agency_gstin: str | None = None
    invoice_number: str
    amount_paid: float = 0.0
    items: list[ScannedItemConfirm]


@router.post("/scan-bill")
async def scan_agency_bill(
    file: UploadFile | None = File(default=None),
    preset: str = Form(default="itc"),
    current_user: User = Depends(get_current_user),
):
    file_bytes = await file.read() if file else None
    filename = file.filename if file and file.filename else f"{preset}_agency_bill.jpg"
    return parse_agency_bill_bytes(file_bytes, filename, preset=preset)


@router.post("/confirm-scanned-bill", status_code=201)
def confirm_scanned_bill(
    payload: ConfirmScannedBillRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    shop_id = current_user.shop_id
    agency = (
        db.query(Party)
        .filter(Party.shop_id == shop_id, Party.name == payload.agency_name, Party.party_type == "AGENCY")
        .first()
    )
    if not agency:
        state_code = (
            payload.agency_gstin[:2]
            if payload.agency_gstin and len(payload.agency_gstin) >= 2 and payload.agency_gstin[:2].isdigit()
            else "37"
        )
        agency = Party(
            shop_id=shop_id,
            name=payload.agency_name,
            party_type="AGENCY",
            phone="919848099999",
            gstin=payload.agency_gstin,
            state_code=state_code,
        )
        db.add(agency)
        db.flush()

    invoice_items = []
    for item in payload.items:
        sku_clean = item.sku.strip().upper()
        prod = db.query(StockItem).filter(StockItem.shop_id == shop_id, StockItem.sku == sku_clean).first()
        if not prod:
            prod = StockItem(
                shop_id=shop_id,
                sku=sku_clean,
                name=item.name,
                hsn_code=item.hsn_code,
                gst_rate=item.gst_rate,
                units_per_pack=max(item.units_per_pack, 1),
                stock_in_base_units=0,
                purchase_price=item.purchase_price_per_unit,
                wholesale_price=round(item.purchase_price_per_unit * 1.12, 2),
            )
            db.add(prod)
            db.flush()
        invoice_items.append(
            InvoiceItemInput(
                product_id=prod.id,
                qty=max(item.qty_packs, 1),
                unit_type="pack",
                unit_price=item.purchase_price_per_unit,
            )
        )

    db.commit()

    unique_inv_no = payload.invoice_number.strip()
    if db.query(Invoice).filter(Invoice.shop_id == shop_id, Invoice.invoice_number == unique_inv_no).first():
        unique_inv_no = f"{unique_inv_no}-{db.query(Invoice).filter(Invoice.shop_id == shop_id).count() + 1}"

    return create_invoice(
        InvoiceCreate(
            invoice_number=unique_inv_no,
            invoice_type="PURCHASE",
            party_id=agency.id,
            amount_paid=payload.amount_paid,
            items=invoice_items,
        ),
        current_user=current_user,
        db=db,
    )


@router.post("/parse-voice")
def parse_voice_order(
    payload: VoiceOrderRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    products = db.query(StockItem).filter(StockItem.shop_id == current_user.shop_id).all()
    customers = db.query(Party).filter(Party.shop_id == current_user.shop_id, Party.party_type == "CUSTOMER").all()
    return parse_voice_order_text(payload.transcript, products, customers)


@router.post("/assistant")
def business_assistant(
    payload: AssistantQueryRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Unified AI Business Copilot ported from VyaparOS + enriched with ShopFlow metrics
    shop_id = current_user.shop_id
    q = payload.question.strip().lower()

    if any(k in q for k in ["low", "stock", "reorder", "inventory"]):
        low = (
            db.query(StockItem)
            .filter(StockItem.shop_id == shop_id, StockItem.stock_in_base_units <= StockItem.reorder_level)
            .all()
        )
        if not low:
            return {"answer": "All SKUs are comfortably above their reorder thresholds.", "category": "INVENTORY"}
        lines = [
            f"• {p.name} ({p.sku}): {p.stock_in_base_units} {p.base_unit} left (Reorder at {p.reorder_level})"
            for p in low
        ]
        return {
            "answer": f"Found {len(low)} low-stock SKU(s) needing immediate restock:\n" + "\n".join(lines),
            "category": "INVENTORY",
        }

    if any(k in q for k in ["customer", "collect", "receivable", "udhaar", "due"]):
        customers = db.query(Party).filter(Party.shop_id == shop_id, Party.party_type == "CUSTOMER").all()
        dues = [(c, compute_party_balance(db, c)) for c in customers]
        dues = [(c, bal) for c, bal in dues if bal > 0]
        dues.sort(key=lambda x: x[1], reverse=True)
        if not dues:
            return {"answer": "Zero pending customer udhaar! All customer accounts are settled.", "category": "RECEIVABLES"}
        total = sum(b for _, b in dues)
        lines = [f"• {c.name}: ₹{b:,.2f} (Limit ₹{c.credit_limit:,.0f})" for c, b in dues[:5]]
        return {
            "answer": f"Total Customer Receivables: ₹{total:,.2f} across {len(dues)} buyers:\n" + "\n".join(lines),
            "category": "RECEIVABLES",
        }

    if any(k in q for k in ["supplier", "agency", "payable", "pay"]):
        agencies = db.query(Party).filter(Party.shop_id == shop_id, Party.party_type == "AGENCY").all()
        dues = [(a, compute_party_balance(db, a)) for a in agencies]
        dues = [(a, bal) for a, bal in dues if bal > 0]
        dues.sort(key=lambda x: x[1], reverse=True)
        if not dues:
            return {"answer": "No pending agency payables right now.", "category": "PAYABLES"}
        total = sum(b for _, b in dues)
        lines = [f"• {a.name}: ₹{b:,.2f}" for a, b in dues[:5]]
        return {
            "answer": f"Total Agency Payables: ₹{total:,.2f}:\n" + "\n".join(lines),
            "category": "PAYABLES",
        }

    if any(k in q for k in ["gst", "tax", "eway", "e-way"]):
        sales = db.query(Invoice).filter(Invoice.shop_id == shop_id, Invoice.invoice_type == "SALE").all()
        purchases = db.query(Invoice).filter(Invoice.shop_id == shop_id, Invoice.invoice_type == "PURCHASE").all()
        out_gst = sum(i.cgst_amount + i.sgst_amount + i.igst_amount for i in sales)
        in_gst = sum(i.cgst_amount + i.sgst_amount + i.igst_amount for i in purchases)
        eway = sum(1 for i in sales if i.eway_bill_required)
        return {
            "answer": (
                f"GST Summary:\n"
                f"• Output GST (Sales): ₹{out_gst:,.2f}\n"
                f"• Input Tax Credit (Purchases): ₹{in_gst:,.2f}\n"
                f"• Net Est. GST Payable: ₹{max(out_gst - in_gst, 0.0):,.2f}\n"
                f"• E-Way Bill Eligible Invoices (> ₹50,000): {eway}"
            ),
            "category": "GST",
        }

    products = db.query(StockItem).filter(StockItem.shop_id == shop_id).all()
    stock_val = sum(p.stock_in_base_units * p.purchase_price for p in products)
    return {
        "answer": (
            f"Business Pulse: You hold ₹{stock_val:,.2f} in wholesale stock across {len(products)} SKUs. "
            "Ask me about: 'low stock items', 'customer collections', 'agency payables', or 'GST summary'."
        ),
        "category": "OVERVIEW",
    }
