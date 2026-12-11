from sqlalchemy.orm import Session
from app.core.config import settings
from app.models.shop import ShopProfile


def get_shop_by_id(db: Session, shop_id: int) -> ShopProfile:
    shop = db.query(ShopProfile).filter(ShopProfile.id == shop_id).first()
    if shop is None:
        shop = db.query(ShopProfile).first()
    return shop


def get_state_code(gstin: str | None, fallback_state: str = "37") -> str:
    if gstin and len(gstin.strip()) >= 2 and gstin.strip()[:2].isdigit():
        return gstin.strip()[:2]
    return fallback_state


def calculate_line_item(
    qty: int,
    unit_type: str,
    units_per_pack: int,
    price_per_base_unit: float,
    gst_rate: float,
) -> dict:
    base_units_total = qty * units_per_pack if unit_type == "pack" else qty
    taxable_value = round(base_units_total * price_per_base_unit, 2)
    tax_amount = round(taxable_value * (gst_rate / 100.0), 2)
    line_total = round(taxable_value + tax_amount, 2)
    return {
        "base_units_total": base_units_total,
        "taxable_value": taxable_value,
        "tax_amount": tax_amount,
        "line_total": line_total,
    }


def compute_invoice_totals(
    line_results: list[dict],
    party_gstin: str | None,
    party_state_code: str,
    seller_gstin: str | None = None,
) -> dict:
    seller_state = get_state_code(seller_gstin or settings.SHOP_GSTIN, "37")
    buyer_state = get_state_code(party_gstin, party_state_code or seller_state)
    is_interstate = seller_state != buyer_state

    subtotal = round(sum(item["taxable_value"] for item in line_results), 2)
    total_tax = round(sum(item["tax_amount"] for item in line_results), 2)

    if is_interstate:
        cgst, sgst, igst = 0.0, 0.0, total_tax
    else:
        cgst = round(total_tax / 2.0, 2)
        sgst = round(total_tax - cgst, 2)
        igst = 0.0

    grand_total = round(subtotal + total_tax, 2)
    eway_bill_required = grand_total > 50000.0

    return {
        "subtotal": subtotal,
        "cgst_amount": cgst,
        "sgst_amount": sgst,
        "igst_amount": igst,
        "grand_total": grand_total,
        "is_interstate": is_interstate,
        "eway_bill_required": eway_bill_required,
    }
