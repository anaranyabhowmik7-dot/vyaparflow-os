from datetime import datetime, timezone
from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base


class StockItem(Base):
    __tablename__ = "stock_items"
    __table_args__ = (UniqueConstraint("shop_id", "sku", name="uq_shop_sku"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    shop_id: Mapped[int] = mapped_column(Integer, ForeignKey("shops.id", ondelete="CASCADE"), nullable=False, index=True)
    sku: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    hsn_code: Mapped[str] = mapped_column(String(16), nullable=False, default="1512")
    gst_rate: Mapped[float] = mapped_column(Float, nullable=False, default=5.0)
    base_unit: Mapped[str] = mapped_column(String(20), nullable=False, default="pcs")
    pack_unit: Mapped[str] = mapped_column(String(20), nullable=False, default="carton")
    units_per_pack: Mapped[int] = mapped_column(Integer, nullable=False, default=12)
    stock_in_base_units: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reorder_level: Mapped[int] = mapped_column(Integer, nullable=False, default=24)
    purchase_price: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    wholesale_price: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)


class StockMovement(Base):
    __tablename__ = "stock_movements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    shop_id: Mapped[int] = mapped_column(Integer, ForeignKey("shops.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("stock_items.id", ondelete="CASCADE"), nullable=False, index=True)
    change_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(64), nullable=False)
    reference_invoice_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("invoices.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
