import csv
import io
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.invoice import Invoice, InvoiceItem
from app.models.ledger import LedgerEntry
from app.models.party import Party
from app.models.stock import StockItem, StockMovement
from app.models.user import User
from app.routes.parties import compute_party_balance
from app.services.gst_engine import calculate_line_item, compute_invoice_totals, get_shop_by_id
from app.services.pdf_generator import (
    build_upi_link,
    generate_invoice_pdf,
    render_printable_invoice_html,
)
from app.services.qr_pure import generate_qr_svg

router = APIRouter(prefix="/api/invoice", tags=["Invoices & GST Billing"])


class InvoiceItemInput(BaseModel):
    product_id: int
    qty: int = Field(..., gt=0)
    unit_type: Literal["pack", "base"] = "pack"
    unit_price: float | None = Field(default=None, ge=0.0)

    @field_validator("unit_type", mode="before")
    @classmethod
    def normalize_unit_type(cls, value: str) -> str:
        return value.strip().lower() if isinstance(value, str) else value


class InvoiceCreate(BaseModel):
    invoice_number: str | None = None
    invoice_type: Literal["SALE", "PURCHASE"] = "SALE"
    party_id: int
    amount_paid: float = Field(default=0.0, ge=0.0)
    payment_mode: Literal["CASH", "UPI", "BANK"] = "UPI"
    items: list[InvoiceItemInput] = Field(..., min_length=1)

    @field_validator("invoice_type", "payment_mode", mode="before")
    @classmethod
    def normalize_upper(cls, value: str) -> str:
        return value.strip().upper() if isinstance(value, str) else value


def serialize_invoice(inv: Invoice, party_name: str, shop_name: str, upi_id: str) -> dict:
    balance_due = max(round(inv.grand_total - inv.amount_paid, 2), 0.0)
    return {
        "id": inv.id,
        "invoice_number": inv.invoice_number,
        "invoice_type": inv.invoice_type,
        "party_id": inv.party_id,
        "party_name": party_name,
        "subtotal": inv.subtotal,
        "cgst_amount": inv.cgst_amount,
        "sgst_amount": inv.sgst_amount,
        "igst_amount": inv.igst_amount,
        "grand_total": inv.grand_total,
        "amount_paid": inv.amount_paid,
        "balance_due": balance_due,
        "is_interstate": inv.is_interstate,
        "eway_bill_required": inv.eway_bill_required,
        "status": inv.status,
        "due_date": inv.due_date.isoformat() if inv.due_date else None,
        "created_at": inv.created_at.isoformat(),
        "upi_link": build_upi_link(balance_due if balance_due > 0 else inv.grand_total, inv.invoice_number, upi_id, shop_name),
        "pdf_url": f"/api/invoice/{inv.id}/pdf",
        "print_url": f"/api/invoice/{inv.id}/print",
        "qr_url": f"/api/invoice/{inv.id}/qr.svg",
        "items": [
            {
                "product_id": it.product_id,
                "product_name": it.product_name,
                "hsn_code": it.hsn_code,
                "gst_rate": it.gst_rate,
                "qty": it.qty,
                "unit_type": it.unit_type,
                "base_units_total": it.base_units_total,
                "unit_price": it.unit_price,
                "taxable_value": it.taxable_value,
                "tax_amount": it.tax_amount,
                "line_total": it.line_total,
            }
            for it in inv.items
        ],
    }


def _resolve_invoice_number(db: Session, shop_id: int, inv_type: str, custom_number: str | None) -> str:
    if custom_number and custom_number.strip():
        cleaned = custom_number.strip()
        if db.query(Invoice.id).filter(Invoice.shop_id == shop_id, Invoice.invoice_number == cleaned).first():
            raise HTTPException(status_code=400, detail="Invoice number already exists")
        return cleaned

    prefix = "VF" if inv_type == "SALE" else "PUR"
    seq = db.query(Invoice).filter(Invoice.shop_id == shop_id).count() + 1001
    candidate = f"{prefix}-{shop_id}-{seq}"
    while db.query(Invoice.id).filter(Invoice.shop_id == shop_id, Invoice.invoice_number == candidate).first():
        seq += 1
        candidate = f"{prefix}-{shop_id}-{seq}"
    return candidate


def _determine_status(grand_total: float, amount_paid: float) -> str:
    if amount_paid >= grand_total:
        return "PAID"
    if amount_paid > 0:
        return "PARTIAL"
    return "UNPAID"


@router.get("/")
def list_invoices(
    invoice_type: str | None = None,
    status: str | None = None,
    search: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    shop = get_shop_by_id(db, current_user.shop_id)
    query = db.query(Invoice).filter(Invoice.shop_id == current_user.shop_id)
    if invoice_type:
        query = query.filter(Invoice.invoice_type == invoice_type.strip().upper())
    if status:
        query = query.filter(Invoice.status == status.strip().upper())

    invoices = query.order_by(Invoice.created_at.desc(), Invoice.id.desc()).all()
    party_map = {p.id: p.name for p in db.query(Party).filter(Party.shop_id == current_user.shop_id).all()}

    results = [
        serialize_invoice(inv, party_map.get(inv.party_id, "Unknown"), shop.shop_name, shop.upi_id)
        for inv in invoices
    ]
    if search and search.strip():
        q = search.strip().lower()
        results = [
            r for r in results
            if q in r["invoice_number"].lower() or q in r["party_name"].lower()
        ]
    return results


@router.get("/export/gstr1")
def export_gstr1_csv(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sales = (
        db.query(Invoice)
        .filter(Invoice.shop_id == current_user.shop_id, Invoice.invoice_type == "SALE")
        .order_by(Invoice.created_at.desc())
        .all()
    )
    party_map = {p.id: p for p in db.query(Party).filter(Party.shop_id == current_user.shop_id).all()}

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Invoice Number",
            "Invoice Date",
            "Customer Name",
            "Customer GSTIN",
            "Place of Supply (State Code)",
            "Taxable Value",
            "CGST",
            "SGST",
            "IGST",
            "Invoice Total",
            "E-Way Bill Required",
        ]
    )
    for inv in sales:
        party = party_map.get(inv.party_id)
        writer.writerow(
            [
                inv.invoice_number,
                inv.created_at.strftime("%Y-%m-%d"),
                party.name if party else "",
                party.gstin if party and party.gstin else "Unregistered",
                party.state_code if party else "",
                f"{inv.subtotal:.2f}",
                f"{inv.cgst_amount:.2f}",
                f"{inv.sgst_amount:.2f}",
                f"{inv.igst_amount:.2f}",
                f"{inv.grand_total:.2f}",
                "YES" if inv.eway_bill_required else "NO",
            ]
        )

    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="vyaparflow_gstr1_sales.csv"'},
    )


@router.get("/{invoice_id}")
def get_invoice(
    invoice_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.query(Invoice).filter(Invoice.id == invoice_id, Invoice.shop_id == current_user.shop_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    party = db.query(Party).filter(Party.id == inv.party_id).first()
    shop = get_shop_by_id(db, current_user.shop_id)
    data = serialize_invoice(inv, party.name if party else "Unknown", shop.shop_name, shop.upi_id)
    data["party_phone"] = party.phone if party else ""
    data["party_gstin"] = party.gstin if party else None
    data["party_state_code"] = party.state_code if party else ""
    data["party_address"] = party.address if party else ""
    data["shop"] = {
        "shop_name": shop.shop_name,
        "gstin": shop.gstin,
        "address": shop.address,
        "phone": shop.phone,
        "upi_id": shop.upi_id,
    }
    return data


@router.post("/", status_code=201)
def create_invoice(
    payload: InvoiceCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    shop = get_shop_by_id(db, current_user.shop_id)
    party = db.query(Party).filter(Party.id == payload.party_id, Party.shop_id == current_user.shop_id).first()
    if not party:
        raise HTTPException(status_code=404, detail="Customer/Agency not found")

    inv_type = payload.invoice_type
    invoice_number = _resolve_invoice_number(db, current_user.shop_id, inv_type, payload.invoice_number)

    products_cache: dict[int, StockItem] = {}
    requested_base_units: dict[int, int] = defaultdict(int)
    prepared_items: list[tuple[StockItem, InvoiceItemInput, float, dict]] = []
    line_calcs: list[dict] = []

    for req_item in payload.items:
        product = products_cache.get(req_item.product_id)
        if product is None:
            product = db.query(StockItem).filter(
                StockItem.id == req_item.product_id, StockItem.shop_id == current_user.shop_id
            ).first()
            if not product:
                raise HTTPException(status_code=404, detail=f"Product ID {req_item.product_id} not found")
            products_cache[req_item.product_id] = product

        default_price = product.wholesale_price if inv_type == "SALE" else product.purchase_price
        price = req_item.unit_price if req_item.unit_price is not None else default_price

        calc = calculate_line_item(
            qty=req_item.qty,
            unit_type=req_item.unit_type,
            units_per_pack=product.units_per_pack,
            price_per_base_unit=price,
            gst_rate=product.gst_rate,
        )

        if inv_type == "SALE":
            requested_base_units[product.id] += calc["base_units_total"]
            if product.stock_in_base_units < requested_base_units[product.id]:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Insufficient stock for {product.name}. "
                        f"Available: {product.stock_in_base_units} {product.base_unit}, "
                        f"Requested: {requested_base_units[product.id]}"
                    ),
                )

        line_calcs.append(calc)
        prepared_items.append((product, req_item, price, calc))

    totals = compute_invoice_totals(line_calcs, party.gstin, party.state_code, seller_gstin=shop.gstin)
    grand_total = totals["grand_total"]
    amount_paid = round(min(payload.amount_paid, grand_total), 2)
    status = _determine_status(grand_total, amount_paid)

    credit_warning = None
    if inv_type == "SALE":
        current_balance = compute_party_balance(db, party)
        projected = round(current_balance + (grand_total - amount_paid), 2)
        if projected > party.credit_limit:
            credit_warning = (
                f"Credit limit exceeded! Projected due Rs {projected:,.2f} > limit Rs {party.credit_limit:,.2f}"
            )

    now = datetime.now(timezone.utc)
    try:
        invoice = Invoice(
            shop_id=current_user.shop_id,
            created_by_user_id=current_user.id,
            invoice_number=invoice_number,
            invoice_type=inv_type,
            party_id=party.id,
            subtotal=totals["subtotal"],
            cgst_amount=totals["cgst_amount"],
            sgst_amount=totals["sgst_amount"],
            igst_amount=totals["igst_amount"],
            grand_total=grand_total,
            amount_paid=amount_paid,
            is_interstate=totals["is_interstate"],
            eway_bill_required=totals["eway_bill_required"],
            status=status,
            due_date=now + timedelta(days=party.credit_days),
            created_at=now,
        )
        db.add(invoice)
        db.flush()

        for product, req_item, price, calc in prepared_items:
            db.add(
                InvoiceItem(
                    invoice_id=invoice.id,
                    product_id=product.id,
                    product_name=product.name,
                    hsn_code=product.hsn_code,
                    gst_rate=product.gst_rate,
                    qty=req_item.qty,
                    unit_type=req_item.unit_type,
                    base_units_total=calc["base_units_total"],
                    unit_price=price,
                    taxable_value=calc["taxable_value"],
                    tax_amount=calc["tax_amount"],
                    line_total=calc["line_total"],
                )
            )
            delta = -calc["base_units_total"] if inv_type == "SALE" else calc["base_units_total"]
            product.stock_in_base_units += delta
            db.add(
                StockMovement(
                    shop_id=current_user.shop_id,
                    product_id=product.id,
                    change_qty=delta,
                    reason=inv_type,
                    reference_invoice_id=invoice.id,
                )
            )

        if inv_type == "SALE":
            db.add(
                LedgerEntry(
                    shop_id=current_user.shop_id,
                    party_id=party.id,
                    invoice_id=invoice.id,
                    entry_type="DEBIT",
                    amount=grand_total,
                    payment_mode="CREDIT_BILL",
                    notes=f"Tax Invoice {invoice_number}",
                )
            )
            if amount_paid > 0:
                db.add(
                    LedgerEntry(
                        shop_id=current_user.shop_id,
                        party_id=party.id,
                        invoice_id=invoice.id,
                        entry_type="CREDIT",
                        amount=amount_paid,
                        payment_mode=payload.payment_mode,
                        notes=f"Payment received on {invoice_number}",
                    )
                )
        else:
            db.add(
                LedgerEntry(
                    shop_id=current_user.shop_id,
                    party_id=party.id,
                    invoice_id=invoice.id,
                    entry_type="CREDIT",
                    amount=grand_total,
                    payment_mode="CREDIT_BILL",
                    notes=f"Agency Purchase {invoice_number}",
                )
            )
            if amount_paid > 0:
                db.add(
                    LedgerEntry(
                        shop_id=current_user.shop_id,
                        party_id=party.id,
                        invoice_id=invoice.id,
                        entry_type="DEBIT",
                        amount=amount_paid,
                        payment_mode=payload.payment_mode,
                        notes=f"Paid to agency on {invoice_number}",
                    )
                )

        db.commit()
        db.refresh(invoice)
    except Exception:
        db.rollback()
        raise

    data = serialize_invoice(invoice, party.name, shop.shop_name, shop.upi_id)
    data["credit_warning"] = credit_warning
    return data


@router.get("/{invoice_id}/qr.svg")
def get_invoice_qr_svg(invoice_id: int, db: Session = Depends(get_db)):
    invoice = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    shop = get_shop_by_id(db, invoice.shop_id)
    due = max(round(invoice.grand_total - invoice.amount_paid, 2), 0.0)
    upi_uri = build_upi_link(due if due > 0 else invoice.grand_total, invoice.invoice_number, shop.upi_id, shop.shop_name)
    svg = generate_qr_svg(upi_uri, box_size=4, border=3)
    return Response(content=svg, media_type="image/svg+xml")


@router.get("/{invoice_id}/print", response_class=HTMLResponse)
def print_invoice_html(invoice_id: int, db: Session = Depends(get_db)):
    invoice = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    party = db.query(Party).filter(Party.id == invoice.party_id).first()
    shop = get_shop_by_id(db, invoice.shop_id)
    return HTMLResponse(content=render_printable_invoice_html(invoice, party, shop))


@router.get("/{invoice_id}/pdf")
def download_invoice_pdf(invoice_id: int, db: Session = Depends(get_db)):
    invoice = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    party = db.query(Party).filter(Party.id == invoice.party_id).first()
    shop = get_shop_by_id(db, invoice.shop_id)
    pdf_bytes = generate_invoice_pdf(invoice, party, shop)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{invoice.invoice_number}.pdf"'},
    )
