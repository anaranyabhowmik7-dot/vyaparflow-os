from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.models.invoice import Invoice, InvoiceItem
from app.models.ledger import LedgerEntry
from app.models.party import Party
from app.models.shop import ShopProfile
from app.models.stock import StockItem, StockMovement
from app.models.user import User


def seed_shop_starter_data(db: Session, shop_id: int, created_by_user_id: int | None = None) -> None:
    if db.query(Party).filter(Party.shop_id == shop_id).count() > 0:
        return

    now = datetime.now(timezone.utc)

    c1 = Party(
        shop_id=shop_id,
        name="Sai Kirana & General Mart",
        party_type="CUSTOMER",
        phone="919848011111",
        gstin="37AABCS1111K1Z5",
        state_code="37",
        address="Governorpet, Vijayawada",
        credit_limit=120000.0,
        credit_days=30,
    )
    c2 = Party(
        shop_id=shop_id,
        name="Balaji Super Market",
        party_type="CUSTOMER",
        phone="919848022222",
        gstin="37BBBCK2222L1Z9",
        state_code="37",
        address="Benz Circle, Vijayawada",
        credit_limit=80000.0,
        credit_days=30,
    )
    c3 = Party(
        shop_id=shop_id,
        name="Hyderabad Metro Mart (Inter-State)",
        party_type="CUSTOMER",
        phone="919848033333",
        gstin="36CCCHM3333M1Z1",
        state_code="36",
        address="Begum Bazaar, Hyderabad",
        credit_limit=200000.0,
        credit_days=45,
    )
    a1 = Party(
        shop_id=shop_id,
        name="ITC Wholesale Distributors",
        party_type="AGENCY",
        phone="919848044444",
        gstin="37AAACI5950L1Z2",
        state_code="37",
        address="Auto Nagar, Vijayawada",
        credit_limit=500000.0,
        credit_days=30,
    )
    a2 = Party(
        shop_id=shop_id,
        name="HUL Regional Stockist",
        party_type="AGENCY",
        phone="919848055555",
        gstin="37AAACH1004N1Z8",
        state_code="37",
        address="Guntur Industrial Estate",
        credit_limit=400000.0,
        credit_days=21,
    )
    db.add_all([c1, c2, c3, a1, a2])
    db.flush()

    p1 = StockItem(
        shop_id=shop_id,
        sku="OIL-SUN-1L",
        name="Freedom Sunflower Oil 1L",
        hsn_code="1512",
        gst_rate=5.0,
        base_unit="pcs",
        pack_unit="carton",
        units_per_pack=12,
        stock_in_base_units=120,
        reorder_level=36,
        purchase_price=124.0,
        wholesale_price=138.0,
    )
    p2 = StockItem(
        shop_id=shop_id,
        sku="DET-SURF-1KG",
        name="Surf Excel Quick Wash 1kg",
        hsn_code="3402",
        gst_rate=18.0,
        base_unit="pcs",
        pack_unit="box",
        units_per_pack=10,
        stock_in_base_units=18,
        reorder_level=30,
        purchase_price=182.0,
        wholesale_price=205.0,
    )
    p3 = StockItem(
        shop_id=shop_id,
        sku="ATTA-AASH-5KG",
        name="Aashirvaad Shudh Chakki Atta 5kg",
        hsn_code="1101",
        gst_rate=5.0,
        base_unit="bag",
        pack_unit="bundle",
        units_per_pack=6,
        stock_in_base_units=72,
        reorder_level=24,
        purchase_price=215.0,
        wholesale_price=240.0,
    )
    p4 = StockItem(
        shop_id=shop_id,
        sku="DAL-TOOR-1KG",
        name="Premium Toor Dal 1kg",
        hsn_code="0713",
        gst_rate=5.0,
        base_unit="bag",
        pack_unit="sack",
        units_per_pack=30,
        stock_in_base_units=25,
        reorder_level=45,
        purchase_price=105.0,
        wholesale_price=125.0,
    )
    p5 = StockItem(
        shop_id=shop_id,
        sku="TEA-RED-500G",
        name="Brooke Bond Red Label Tea 500g",
        hsn_code="0902",
        gst_rate=5.0,
        base_unit="pcs",
        pack_unit="carton",
        units_per_pack=20,
        stock_in_base_units=140,
        reorder_level=40,
        purchase_price=230.0,
        wholesale_price=260.0,
    )
    db.add_all([p1, p2, p3, p4, p5])
    db.flush()

    inv1 = Invoice(
        shop_id=shop_id,
        created_by_user_id=created_by_user_id,
        invoice_number=f"VF-{shop_id}-1001",
        invoice_type="SALE",
        party_id=c1.id,
        subtotal=16560.0,
        cgst_amount=414.0,
        sgst_amount=414.0,
        igst_amount=0.0,
        grand_total=17388.0,
        amount_paid=5000.0,
        is_interstate=False,
        eway_bill_required=False,
        status="PARTIAL",
        due_date=now - timedelta(days=12),
        created_at=now - timedelta(days=42),
    )
    inv1.items.append(
        InvoiceItem(
            product_id=p1.id,
            product_name=p1.name,
            hsn_code=p1.hsn_code,
            gst_rate=p1.gst_rate,
            qty=10,
            unit_type="pack",
            base_units_total=120,
            unit_price=138.0,
            taxable_value=16560.0,
            tax_amount=828.0,
            line_total=17388.0,
        )
    )

    inv2 = Invoice(
        shop_id=shop_id,
        created_by_user_id=created_by_user_id,
        invoice_number=f"VF-{shop_id}-1002",
        invoice_type="SALE",
        party_id=c2.id,
        subtotal=20500.0,
        cgst_amount=1845.0,
        sgst_amount=1845.0,
        igst_amount=0.0,
        grand_total=24190.0,
        amount_paid=0.0,
        is_interstate=False,
        eway_bill_required=False,
        status="UNPAID",
        due_date=now - timedelta(days=38),
        created_at=now - timedelta(days=68),
    )
    inv2.items.append(
        InvoiceItem(
            product_id=p2.id,
            product_name=p2.name,
            hsn_code=p2.hsn_code,
            gst_rate=p2.gst_rate,
            qty=10,
            unit_type="pack",
            base_units_total=100,
            unit_price=205.0,
            taxable_value=20500.0,
            tax_amount=3690.0,
            line_total=24190.0,
        )
    )

    inv3 = Invoice(
        shop_id=shop_id,
        created_by_user_id=created_by_user_id,
        invoice_number=f"VF-{shop_id}-1003",
        invoice_type="SALE",
        party_id=c3.id,
        subtotal=52000.0,
        cgst_amount=0.0,
        sgst_amount=0.0,
        igst_amount=2600.0,
        grand_total=54600.0,
        amount_paid=20000.0,
        is_interstate=True,
        eway_bill_required=True,
        status="PARTIAL",
        due_date=now + timedelta(days=35),
        created_at=now - timedelta(days=10),
    )
    inv3.items.append(
        InvoiceItem(
            product_id=p5.id,
            product_name=p5.name,
            hsn_code=p5.hsn_code,
            gst_rate=p5.gst_rate,
            qty=10,
            unit_type="pack",
            base_units_total=200,
            unit_price=260.0,
            taxable_value=52000.0,
            tax_amount=2600.0,
            line_total=54600.0,
        )
    )

    pur1 = Invoice(
        shop_id=shop_id,
        created_by_user_id=created_by_user_id,
        invoice_number=f"PUR-{shop_id}-901",
        invoice_type="PURCHASE",
        party_id=a1.id,
        subtotal=29760.0,
        cgst_amount=744.0,
        sgst_amount=744.0,
        igst_amount=0.0,
        grand_total=31248.0,
        amount_paid=10000.0,
        is_interstate=False,
        eway_bill_required=False,
        status="PARTIAL",
        due_date=now + timedelta(days=15),
        created_at=now - timedelta(days=15),
    )
    pur1.items.append(
        InvoiceItem(
            product_id=p1.id,
            product_name=p1.name,
            hsn_code=p1.hsn_code,
            gst_rate=p1.gst_rate,
            qty=20,
            unit_type="pack",
            base_units_total=240,
            unit_price=124.0,
            taxable_value=29760.0,
            tax_amount=1488.0,
            line_total=31248.0,
        )
    )

    db.add_all([inv1, inv2, inv3, pur1])
    db.flush()

    db.add_all(
        [
            LedgerEntry(shop_id=shop_id, party_id=c1.id, invoice_id=inv1.id, entry_type="DEBIT", amount=17388.0, payment_mode="CREDIT_BILL", notes=f"Tax Invoice {inv1.invoice_number}", created_at=inv1.created_at),
            LedgerEntry(shop_id=shop_id, party_id=c1.id, invoice_id=inv1.id, entry_type="CREDIT", amount=5000.0, payment_mode="UPI", notes="Part payment via UPI", created_at=inv1.created_at + timedelta(days=2)),
            LedgerEntry(shop_id=shop_id, party_id=c2.id, invoice_id=inv2.id, entry_type="DEBIT", amount=24190.0, payment_mode="CREDIT_BILL", notes=f"Tax Invoice {inv2.invoice_number}", created_at=inv2.created_at),
            LedgerEntry(shop_id=shop_id, party_id=c3.id, invoice_id=inv3.id, entry_type="DEBIT", amount=54600.0, payment_mode="CREDIT_BILL", notes=f"Inter-state Sale {inv3.invoice_number}", created_at=inv3.created_at),
            LedgerEntry(shop_id=shop_id, party_id=c3.id, invoice_id=inv3.id, entry_type="CREDIT", amount=20000.0, payment_mode="BANK", notes="Advance NEFT", created_at=inv3.created_at),
            LedgerEntry(shop_id=shop_id, party_id=a1.id, invoice_id=pur1.id, entry_type="CREDIT", amount=31248.0, payment_mode="CREDIT_BILL", notes=f"Agency Purchase {pur1.invoice_number}", created_at=pur1.created_at),
            LedgerEntry(shop_id=shop_id, party_id=a1.id, invoice_id=pur1.id, entry_type="DEBIT", amount=10000.0, payment_mode="BANK", notes="Paid to ITC Distributors", created_at=pur1.created_at + timedelta(days=3)),
        ]
    )

    db.add_all(
        [
            StockMovement(shop_id=shop_id, product_id=p1.id, change_qty=240, reason="PURCHASE", reference_invoice_id=pur1.id, created_at=pur1.created_at),
            StockMovement(shop_id=shop_id, product_id=p1.id, change_qty=-120, reason="SALE", reference_invoice_id=inv1.id, created_at=inv1.created_at),
            StockMovement(shop_id=shop_id, product_id=p2.id, change_qty=-100, reason="SALE", reference_invoice_id=inv2.id, created_at=inv2.created_at),
            StockMovement(shop_id=shop_id, product_id=p5.id, change_qty=-200, reason="SALE", reference_invoice_id=inv3.id, created_at=inv3.created_at),
        ]
    )
    db.commit()


def seed_default_demo_account(db: Session) -> None:
    if db.query(User).filter(User.email == "demo@vyaparflow.in").first():
        return

    shop = ShopProfile(
        shop_name=settings.SHOP_NAME,
        gstin=settings.SHOP_GSTIN,
        state_code="37",
        address=settings.SHOP_ADDRESS,
        phone=settings.SHOP_PHONE,
        upi_id=settings.SHOP_UPI_ID,
    )
    db.add(shop)
    db.flush()

    owner = User(
        shop_id=shop.id,
        full_name="Rajeshwara Rao (Owner)",
        email="demo@vyaparflow.in",
        phone="9848012345",
        password_hash=hash_password("Demo@1234"),
        role="OWNER",
    )
    db.add(owner)
    db.flush()

    seed_shop_starter_data(db, shop_id=shop.id, created_by_user_id=owner.id)


def reset_shop_demo_data(db: Session, shop_id: int, user_id: int) -> None:
    db.query(StockMovement).filter(StockMovement.shop_id == shop_id).delete()
    db.query(LedgerEntry).filter(LedgerEntry.shop_id == shop_id).delete()
    inv_ids = [r[0] for r in db.query(Invoice.id).filter(Invoice.shop_id == shop_id).all()]
    if inv_ids:
        db.query(InvoiceItem).filter(InvoiceItem.invoice_id.in_(inv_ids)).delete(synchronize_session=False)
    db.query(Invoice).filter(Invoice.shop_id == shop_id).delete()
    db.query(StockItem).filter(StockItem.shop_id == shop_id).delete()
    db.query(Party).filter(Party.shop_id == shop_id).delete()
    db.commit()
    seed_shop_starter_data(db, shop_id=shop_id, created_by_user_id=user_id)
