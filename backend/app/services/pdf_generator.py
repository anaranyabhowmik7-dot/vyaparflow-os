import html
import io
from urllib.parse import quote

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from app.core.config import settings
from app.services.qr_pure import generate_qr_matrix, generate_qr_svg


def build_upi_link(
    amount: float,
    invoice_number: str,
    upi_id: str | None = None,
    shop_name: str | None = None,
) -> str:
    payable = max(round(amount, 2), 0.0)
    pa = quote(upi_id or settings.SHOP_UPI_ID)
    pn = quote(shop_name or settings.SHOP_NAME)
    tn = quote(f"Invoice {invoice_number}")
    return f"upi://pay?pa={pa}&pn={pn}&am={payable:.2f}&cu=INR&tn={tn}"


def _draw_vector_qr(c: canvas.Canvas, text: str, x: float, y: float, size_pts: float) -> None:
    """Draws a razor-sharp scannable QR code using ReportLab rectangles (Zero PIL dependency!)."""
    matrix = generate_qr_matrix(text)
    border = 2
    n = len(matrix)
    total_modules = n + 2 * border
    cell = size_pts / total_modules

    # White quiet zone background
    c.setFillColor(colors.white)
    c.rect(x, y, size_pts, size_pts, fill=1, stroke=0)

    c.setFillColor(colors.HexColor("#0f172a"))
    for r, row in enumerate(matrix):
        for col, dark in enumerate(row):
            if dark:
                rx = x + (col + border) * cell
                # PDF y grows upwards, QR rows go downwards
                ry = y + size_pts - (r + border + 1) * cell
                c.rect(rx, ry, cell + 0.15, cell + 0.15, fill=1, stroke=0)


def generate_invoice_pdf(invoice, party, shop) -> bytes:
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    # Header Banner
    c.setFillColor(colors.HexColor("#0f172a"))
    c.rect(0, height - 36 * mm, width, 36 * mm, fill=1, stroke=0)

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 17)
    c.drawString(16 * mm, height - 14 * mm, shop.shop_name)
    c.setFont("Helvetica", 9)
    c.drawString(16 * mm, height - 20.5 * mm, shop.address)
    c.drawString(16 * mm, height - 26 * mm, f"GSTIN: {shop.gstin}  |  Phone: {shop.phone}")
    c.drawString(16 * mm, height - 31.5 * mm, f"UPI ID: {shop.upi_id}")

    doc_title = "GST TAX INVOICE" if invoice.invoice_type == "SALE" else "AGENCY PURCHASE VOUCHER"
    c.setFont("Helvetica-Bold", 13)
    c.drawRightString(width - 16 * mm, height - 14 * mm, doc_title)
    c.setFont("Helvetica", 9)
    c.drawRightString(width - 16 * mm, height - 20.5 * mm, f"Invoice No: {invoice.invoice_number}")
    c.drawRightString(width - 16 * mm, height - 26 * mm, f"Date: {invoice.created_at.strftime('%d-%b-%Y')}")
    c.drawRightString(width - 16 * mm, height - 31.5 * mm, f"Status: {invoice.status}")

    # Party Details
    y = height - 47 * mm
    c.setFillColor(colors.HexColor("#0f172a"))
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(16 * mm, y, "Billed To (Buyer):" if invoice.invoice_type == "SALE" else "Purchased From (Agency):")
    c.setFont("Helvetica-Bold", 11)
    c.drawString(16 * mm, y - 5.5 * mm, party.name)
    c.setFont("Helvetica", 9)
    c.drawString(16 * mm, y - 10.5 * mm, f"Phone: {party.phone}  |  GSTIN: {party.gstin or 'Unregistered'}")
    c.drawString(16 * mm, y - 15.5 * mm, f"State Code: {party.state_code}  |  {party.address or ''}")

    if invoice.eway_bill_required:
        c.setFillColor(colors.HexColor("#fee2e2"))
        c.roundRect(width - 78 * mm, y - 9 * mm, 62 * mm, 8 * mm, 2 * mm, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#b91c1c"))
        c.setFont("Helvetica-Bold", 8.5)
        c.drawCentredString(width - 47 * mm, y - 6 * mm, "E-WAY BILL REQUIRED (> Rs 50,000)")

    # Items Table Header
    y -= 25 * mm
    c.setFillColor(colors.HexColor("#e2e8f0"))
    c.rect(16 * mm, y - 2 * mm, width - 32 * mm, 8 * mm, fill=1, stroke=0)

    c.setFillColor(colors.HexColor("#0f172a"))
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(18 * mm, y + 0.5 * mm, "Item Description")
    c.drawString(76 * mm, y + 0.5 * mm, "HSN")
    c.drawRightString(106 * mm, y + 0.5 * mm, "Qty")
    c.drawRightString(126 * mm, y + 0.5 * mm, "Rate (Rs)")
    c.drawRightString(143 * mm, y + 0.5 * mm, "GST")
    c.drawRightString(166 * mm, y + 0.5 * mm, "Taxable")
    c.drawRightString(width - 18 * mm, y + 0.5 * mm, "Total (Rs)")

    y -= 8 * mm
    c.setFont("Helvetica", 8.5)
    for item in invoice.items:
        c.setFillColor(colors.HexColor("#0f172a"))
        c.drawString(18 * mm, y, item.product_name[:34])
        c.drawString(76 * mm, y, item.hsn_code)
        c.drawRightString(106 * mm, y, f"{item.qty} {item.unit_type} ({item.base_units_total})")
        c.drawRightString(126 * mm, y, f"{item.unit_price:,.2f}")
        c.drawRightString(143 * mm, y, f"{item.gst_rate:.0f}%")
        c.drawRightString(166 * mm, y, f"{item.taxable_value:,.2f}")
        c.drawRightString(width - 18 * mm, y, f"{item.line_total:,.2f}")

        c.setStrokeColor(colors.HexColor("#e2e8f0"))
        c.line(16 * mm, y - 2.5 * mm, width - 16 * mm, y - 2.5 * mm)
        y -= 7.5 * mm

    # Summary & Vector UPI QR Block
    y -= 7 * mm
    due_amount = max(round(invoice.grand_total - invoice.amount_paid, 2), 0.0)
    qr_top_y = y

    c.setFillColor(colors.HexColor("#0f172a"))
    c.setFont("Helvetica", 9.5)
    c.drawRightString(162 * mm, y, "Taxable Subtotal:")
    c.drawRightString(width - 18 * mm, y, f"Rs {invoice.subtotal:,.2f}")
    y -= 5.5 * mm

    if invoice.is_interstate:
        c.drawRightString(162 * mm, y, "IGST (Inter-State):")
        c.drawRightString(width - 18 * mm, y, f"Rs {invoice.igst_amount:,.2f}")
        y -= 5.5 * mm
    else:
        c.drawRightString(162 * mm, y, "CGST:")
        c.drawRightString(width - 18 * mm, y, f"Rs {invoice.cgst_amount:,.2f}")
        y -= 5.5 * mm
        c.drawRightString(162 * mm, y, "SGST:")
        c.drawRightString(width - 18 * mm, y, f"Rs {invoice.sgst_amount:,.2f}")
        y -= 5.5 * mm

    c.setFont("Helvetica-Bold", 11)
    c.drawRightString(162 * mm, y, "Grand Total:")
    c.drawRightString(width - 18 * mm, y, f"Rs {invoice.grand_total:,.2f}")
    y -= 6 * mm

    c.setFont("Helvetica", 9.5)
    c.drawRightString(162 * mm, y, "Amount Paid:")
    c.drawRightString(width - 18 * mm, y, f"Rs {invoice.amount_paid:,.2f}")
    y -= 5.5 * mm

    c.setFillColor(colors.HexColor("#b91c1c") if due_amount > 0 else colors.HexColor("#15803d"))
    c.setFont("Helvetica-Bold", 10.5)
    c.drawRightString(162 * mm, y, "Balance Due:")
    c.drawRightString(width - 18 * mm, y, f"Rs {due_amount:,.2f}")

    # Vector UPI QR Code (No Pillow/PIL needed!)
    qr_amount = due_amount if due_amount > 0 else invoice.grand_total
    upi_uri = build_upi_link(qr_amount, invoice.invoice_number, shop.upi_id, shop.shop_name)

    c.setFillColor(colors.HexColor("#0f172a"))
    c.setFont("Helvetica-Bold", 9)
    c.drawString(16 * mm, qr_top_y + 1 * mm, "Scan & Pay via UPI")
    _draw_vector_qr(c, upi_uri, 16 * mm, qr_top_y - 31 * mm, 30 * mm)
    c.setFont("Helvetica", 8)
    c.drawString(16 * mm, qr_top_y - 35 * mm, f"UPI: {shop.upi_id}  |  Rs {qr_amount:,.2f}")

    # Footer
    c.setFillColor(colors.HexColor("#64748b"))
    c.setFont("Helvetica", 8)
    c.drawCentredString(
        width / 2,
        14 * mm,
        "Generated by ShopFlow OS  |  Computer-generated GST Tax Invoice",
    )

    c.showPage()
    c.save()
    buffer.seek(0)
    return buffer.read()


def render_printable_invoice_html(invoice, party, shop) -> str:
    doc_title = "GST TAX INVOICE" if invoice.invoice_type == "SALE" else "AGENCY PURCHASE VOUCHER"
    party_label = "Billed To (Buyer)" if invoice.invoice_type == "SALE" else "Purchased From (Agency)"
    due_amount = max(round(invoice.grand_total - invoice.amount_paid, 2), 0.0)
    qr_amount = due_amount if due_amount > 0 else invoice.grand_total
    upi_uri = build_upi_link(qr_amount, invoice.invoice_number, shop.upi_id, shop.shop_name)
    qr_svg = generate_qr_svg(upi_uri, box_size=4, border=3)

    rows = []
    for i, it in enumerate(invoice.items, 1):
        rows.append(
            "<tr>"
            f"<td>{i}</td>"
            f"<td><strong>{html.escape(it.product_name)}</strong></td>"
            f"<td>{html.escape(it.hsn_code)}</td>"
            f'<td style="text-align:right">{it.qty} {html.escape(it.unit_type)} ({it.base_units_total})</td>'
            f'<td style="text-align:right">Rs {it.unit_price:,.2f}</td>'
            f'<td style="text-align:right">{it.gst_rate:.0f}%</td>'
            f'<td style="text-align:right">Rs {it.taxable_value:,.2f}</td>'
            f'<td style="text-align:right"><strong>Rs {it.line_total:,.2f}</strong></td>'
            "</tr>"
        )

    if invoice.is_interstate:
        tax_html = f'<tr><td>IGST (Inter-State)</td><td style="text-align:right">Rs {invoice.igst_amount:,.2f}</td></tr>'
    else:
        tax_html = (
            f'<tr><td>CGST</td><td style="text-align:right">Rs {invoice.cgst_amount:,.2f}</td></tr>'
            f'<tr><td>SGST</td><td style="text-align:right">Rs {invoice.sgst_amount:,.2f}</td></tr>'
        )

    eway_html = (
        '<span style="background:#fee2e2;color:#b91c1c;padding:4px 10px;border-radius:6px;font-weight:700;font-size:12px;">E-WAY BILL REQUIRED (&gt; Rs 50,000)</span>'
        if invoice.eway_bill_required
        else ""
    )

    due_color = "#b91c1c" if due_amount > 0 else "#15803d"

    return (
        "<!DOCTYPE html><html><head><meta charset='UTF-8'/>"
        f"<title>{html.escape(invoice.invoice_number)} - {doc_title}</title>"
        "<style>"
        "body{font-family:'Segoe UI',Arial,sans-serif;background:#f1f5f9;margin:0;padding:24px;color:#0f172a;}"
        ".bar{max-width:820px;margin:0 auto 12px;display:flex;justify-content:flex-end;gap:10px;}"
        ".btn{background:#2563eb;color:#fff;border:none;padding:9px 16px;border-radius:8px;font-weight:600;cursor:pointer;text-decoration:none;font-size:13px;}"
        ".sheet{max-width:820px;margin:0 auto;background:#fff;border-radius:12px;overflow:hidden;box-shadow:0 4px 20px rgba(0,0,0,0.08);}"
        ".head{background:#0f172a;color:#fff;padding:22px 26px;display:flex;justify-content:space-between;}"
        ".body{padding:24px 26px;}"
        "table{width:100%;border-collapse:collapse;font-size:13px;}"
        "th,td{padding:8px;border-bottom:1px solid #e2e8f0;text-align:left;}"
        "th{background:#f8fafc;text-transform:uppercase;font-size:11px;color:#475569;}"
        ".bottom{display:flex;justify-content:space-between;margin-top:20px;align-items:flex-start;}"
        "@media print{body{background:#fff;padding:0;}.bar{display:none;}.sheet{box-shadow:none;}}"
        "</style></head><body>"
        "<div class='bar'>"
        f"<a class='btn' style='background:#0f172a' href='/api/invoice/{invoice.id}/pdf'>Download PDF</a>"
        "<button class='btn' onclick='window.print()'>Print Invoice</button>"
        "</div>"
        "<div class='sheet'>"
        "<div class='head'>"
        f"<div><h1 style='margin:0 0 6px;font-size:21px'>{html.escape(shop.shop_name)}</h1>"
        f"<div style='font-size:12px;color:#cbd5e1'>{html.escape(shop.address)}</div>"
        f"<div style='font-size:12px;color:#cbd5e1'>GSTIN: <strong>{html.escape(shop.gstin)}</strong> | {html.escape(shop.phone)}</div></div>"
        f"<div style='text-align:right'><div style='color:#93c5fd;font-weight:700;font-size:14px'>{doc_title}</div>"
        f"<div style='font-size:13px;margin-top:4px'>No: <strong>{html.escape(invoice.invoice_number)}</strong></div>"
        f"<div style='font-size:12px;color:#cbd5e1'>Date: {invoice.created_at.strftime('%d %b %Y')} | {invoice.status}</div></div>"
        "</div><div class='body'>"
        "<div style='display:flex;justify-content:space-between;margin-bottom:18px'>"
        f"<div><div style='font-size:11px;color:#64748b;text-transform:uppercase;font-weight:700'>{party_label}</div>"
        f"<div style='font-size:15px;font-weight:700;margin-top:3px'>{html.escape(party.name)}</div>"
        f"<div style='font-size:13px;color:#475569'>GSTIN: {html.escape(party.gstin or 'Unregistered')} (State {html.escape(party.state_code)}) | Phone: {html.escape(party.phone)}</div></div>"
        f"<div>{eway_html}</div></div>"
        "<table><thead><tr><th>#</th><th>Item</th><th>HSN</th><th style='text-align:right'>Qty</th>"
        "<th style='text-align:right'>Rate</th><th style='text-align:right'>GST</th>"
        "<th style='text-align:right'>Taxable</th><th style='text-align:right'>Total</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
        "<div class='bottom'>"
        "<div style='border:1px solid #e2e8f0;border-radius:10px;padding:12px;text-align:center;background:#f8fafc'>"
        f"<div style='font-weight:700;font-size:12px;margin-bottom:6px'>Scan &amp; Pay via UPI</div>{qr_svg}"
        f"<div style='font-size:11px;margin-top:6px'><strong>{html.escape(shop.upi_id)}</strong></div>"
        f"<div style='font-size:11px;color:#475569'>Amount: Rs {qr_amount:,.2f}</div></div>"
        "<table style='width:310px'>"
        f"<tr><td>Taxable Subtotal</td><td style='text-align:right'>Rs {invoice.subtotal:,.2f}</td></tr>"
        f"{tax_html}"
        f"<tr style='font-size:15px;font-weight:800;border-top:2px solid #0f172a'><td>Grand Total</td><td style='text-align:right'>Rs {invoice.grand_total:,.2f}</td></tr>"
        f"<tr><td>Amount Paid</td><td style='text-align:right'>Rs {invoice.amount_paid:,.2f}</td></tr>"
        f"<tr style='font-size:15px;font-weight:800;color:{due_color}'><td>Balance Due</td><td style='text-align:right'>Rs {due_amount:,.2f}</td></tr>"
        "</table></div></div></div></body></html>"
    )
