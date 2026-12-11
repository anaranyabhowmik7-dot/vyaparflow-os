from collections import defaultdict
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.invoice import Invoice
from app.models.party import Party
from app.models.stock import StockItem
from app.models.user import User
from app.routes.ledger import compute_credit_ageing
from app.routes.parties import compute_party_balance
from app.services.gst_engine import get_shop_by_id, get_state_code

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard KPIs & Monthly Reports"])


@router.get("/summary")
def get_dashboard_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    shop_id = current_user.shop_id
    shop = get_shop_by_id(db, shop_id)
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    sales_invoices = db.query(Invoice).filter(Invoice.shop_id == shop_id, Invoice.invoice_type == "SALE").all()
    purchase_invoices = db.query(Invoice).filter(Invoice.shop_id == shop_id, Invoice.invoice_type == "PURCHASE").all()

    today_sales = round(sum(i.grand_total for i in sales_invoices if i.created_at.strftime("%Y-%m-%d") == today_str), 2)
    today_purchases = round(sum(i.grand_total for i in purchase_invoices if i.created_at.strftime("%Y-%m-%d") == today_str), 2)

    total_sales = round(sum(inv.grand_total for inv in sales_invoices), 2)
    total_collected = round(sum(inv.amount_paid for inv in sales_invoices), 2)
    total_purchases = round(sum(inv.grand_total for inv in purchase_invoices), 2)
    total_gst_output = round(
        sum(inv.cgst_amount + inv.sgst_amount + inv.igst_amount for inv in sales_invoices), 2
    )
    total_gst_input = round(
        sum(inv.cgst_amount + inv.sgst_amount + inv.igst_amount for inv in purchase_invoices), 2
    )
    eway_count = sum(1 for inv in sales_invoices if inv.eway_bill_required)

    customers = db.query(Party).filter(Party.shop_id == shop_id, Party.party_type == "CUSTOMER").all()
    agencies = db.query(Party).filter(Party.shop_id == shop_id, Party.party_type == "AGENCY").all()

    total_receivables = round(sum(max(compute_party_balance(db, c), 0.0) for c in customers), 2)
    total_payables = round(sum(max(compute_party_balance(db, a), 0.0) for a in agencies), 2)

    products = db.query(StockItem).filter(StockItem.shop_id == shop_id).all()
    inventory_value = round(sum(p.stock_in_base_units * p.purchase_price for p in products), 2)
    potential_retail_value = round(sum(p.stock_in_base_units * p.wholesale_price for p in products), 2)
    low_stock_items = [
        {
            "id": p.id,
            "sku": p.sku,
            "name": p.name,
            "pack_unit": p.pack_unit,
            "stock_in_base_units": p.stock_in_base_units,
            "reorder_level": p.reorder_level,
            "base_unit": p.base_unit,
        }
        for p in products
        if p.stock_in_base_units <= p.reorder_level
    ]

    ageing = compute_credit_ageing(db, shop_id)

    return {
        "shop": {
            "shop_name": shop.shop_name,
            "gstin": shop.gstin,
            "state_code": get_state_code(shop.gstin, "37"),
            "upi_id": shop.upi_id,
        },
        "today_sales": today_sales,
        "today_purchases": today_purchases,
        "total_sales": total_sales,
        "total_collected": total_collected,
        "total_purchases": total_purchases,
        "total_gst_output": total_gst_output,
        "total_gst_input": total_gst_input,
        "net_gst_payable": round(max(total_gst_output - total_gst_input, 0.0), 2),
        "eway_count": eway_count,
        "total_receivables": total_receivables,
        "total_payables": total_payables,
        "net_working_position": round(total_receivables - total_payables, 2),
        "inventory_value": inventory_value,
        "potential_retail_value": potential_retail_value,
        "low_stock_count": len(low_stock_items),
        "low_stock_items": low_stock_items,
        "invoice_count": len(sales_invoices),
        "ageing": ageing,
    }


@router.get("/reports/monthly")
def get_monthly_reports(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Ported & enhanced from VyaparOS monthly analytics
    invoices = (
        db.query(Invoice)
        .filter(Invoice.shop_id == current_user.shop_id)
        .order_by(Invoice.created_at.desc())
        .all()
    )
    monthly = defaultdict(lambda: {"sales": 0.0, "purchases": 0.0, "gst_out": 0.0, "gst_in": 0.0, "count": 0})
    for inv in invoices:
        m = inv.created_at.strftime("%Y-%m")
        tax = inv.cgst_amount + inv.sgst_amount + inv.igst_amount
        if inv.invoice_type == "SALE":
            monthly[m]["sales"] = round(monthly[m]["sales"] + inv.grand_total, 2)
            monthly[m]["gst_out"] = round(monthly[m]["gst_out"] + tax, 2)
        else:
            monthly[m]["purchases"] = round(monthly[m]["purchases"] + inv.grand_total, 2)
            monthly[m]["gst_in"] = round(monthly[m]["gst_in"] + tax, 2)
        monthly[m]["count"] += 1

    rows = []
    for month in sorted(monthly.keys(), reverse=True):
        d = monthly[month]
        rows.append(
            {
                "month": month,
                "sales": d["sales"],
                "purchases": d["purchases"],
                "spread": round(d["sales"] - d["purchases"], 2),
                "gst_out": d["gst_out"],
                "gst_in": d["gst_in"],
                "invoice_count": d["count"],
            }
        )
    return rows
