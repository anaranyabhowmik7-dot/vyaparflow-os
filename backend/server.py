"""
VyaparFlow OS — Zero-Dependency Pure-Python Backend Server
Runs 100% on Python's signed standard library (http.server + sqlite3 + urllib),
avoiding Windows Smart App Control blocks on unsigned third-party .pyd/.dll wheels.
"""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse
import base64
import csv
import hashlib
import hmac
import html
import io
import json
import os
import re
import sqlite3
import time
import urllib.request

HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8000"))
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vyaparflow.db")
JWT_SECRET = os.getenv("JWT_SECRET_KEY", "vyaparflow-secret-key-2026")
TOKEN_TTL_SECONDS = 60 * 60 * 24 * 7
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")


# ============================================================================
# 1. PURE-PYTHON ISO/IEC 18004 QR CODE ENCODER (ZERO C/PILLOW DLLS)
# ============================================================================
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    return 0 if (a == 0 or b == 0) else _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        nxt = [0] * (len(poly) + 1)
        fac = _GF_EXP[i]
        for j, coef in enumerate(poly):
            nxt[j] ^= coef
            nxt[j + 1] ^= _gf_mul(coef, fac)
        poly = nxt
    return poly


def _rs_remainder(data: list[int], ec_count: int) -> list[int]:
    gen = _rs_generator(ec_count)
    rem = list(data) + [0] * ec_count
    for i in range(len(data)):
        coef = rem[i]
        if coef != 0:
            for j in range(1, len(gen)):
                rem[i + j] ^= _gf_mul(gen[j], coef)
    return rem[len(data):]


_QR_SPECS = {
    1: (19, 7, 1, 19, 0, 0, []),
    2: (34, 10, 1, 34, 0, 0, [6, 18]),
    3: (55, 15, 1, 55, 0, 0, [6, 22]),
    4: (80, 20, 1, 80, 0, 0, [6, 26]),
    5: (108, 26, 1, 108, 0, 0, [6, 30]),
    6: (136, 18, 2, 68, 0, 0, [6, 34]),
    7: (156, 20, 2, 78, 0, 0, [6, 22, 38]),
    8: (194, 24, 2, 97, 0, 0, [6, 24, 42]),
}


def _qr_encode_data(payload: bytes) -> tuple[int, list[int]]:
    length = len(payload)
    ver = None
    for v, spec in _QR_SPECS.items():
        if (4 + 8 + 8 * length) <= spec[0] * 8:
            ver = v
            break
    if ver is None:
        payload = payload[:190]
        length = len(payload)
        ver = 8

    cap_cw = _QR_SPECS[ver][0]
    bits: list[int] = []

    def push(val: int, width: int) -> None:
        for s in range(width - 1, -1, -1):
            bits.append((val >> s) & 1)

    push(0b0100, 4)
    push(length, 8)
    for b in payload:
        push(b, 8)

    max_bits = cap_cw * 8
    bits.extend([0] * min(4, max_bits - len(bits)))
    while len(bits) % 8 != 0:
        bits.append(0)

    cw: list[int] = []
    for i in range(0, len(bits), 8):
        val = 0
        for b in bits[i : i + 8]:
            val = (val << 1) | b
        cw.append(val)

    pads = (0xEC, 0x11)
    idx = 0
    while len(cw) < cap_cw:
        cw.append(pads[idx & 1])
        idx += 1
    return ver, cw


def _qr_interleave(ver: int, data_cw: list[int]) -> list[int]:
    _, ec_len, g1_b, g1_d, g2_b, g2_d, _ = _QR_SPECS[ver]
    blocks, ecs = [], []
    off = 0
    for _ in range(g1_b):
        blk = data_cw[off : off + g1_d]
        off += g1_d
        blocks.append(blk)
        ecs.append(_rs_remainder(blk, ec_len))
    for _ in range(g2_b):
        blk = data_cw[off : off + g2_d]
        off += g2_d
        blocks.append(blk)
        ecs.append(_rs_remainder(blk, ec_len))

    out: list[int] = []
    for i in range(max(len(b) for b in blocks)):
        for blk in blocks:
            if i < len(blk):
                out.append(blk[i])
    for i in range(ec_len):
        for ec in ecs:
            out.append(ec[i])
    return out


def _qr_format_bits(mask: int) -> int:
    data = (0b01 << 3) | mask
    rem = data << 10
    gen = 0b10100110111
    for i in range(4, -1, -1):
        if (rem >> (i + 10)) & 1:
            rem ^= gen << i
    return ((data << 10) | rem) ^ 0b101010000010010


def _qr_version_bits(ver: int) -> int:
    rem = ver << 12
    gen = 0b1111100100101
    for i in range(5, -1, -1):
        if (rem >> (i + 12)) & 1:
            rem ^= gen << i
    return (ver << 12) | rem


def generate_qr_matrix(text: str) -> list[list[bool]]:
    ver, data_cw = _qr_encode_data(text.encode("utf-8"))
    final_cw = _qr_interleave(ver, data_cw)
    size = 17 + 4 * ver
    mat = [[False] * size for _ in range(size)]
    res = [[False] * size for _ in range(size)]

    def set_fn(r: int, c: int, val: bool) -> None:
        if 0 <= r < size and 0 <= c < size:
            mat[r][c] = val
            res[r][c] = True

    def place_finder(top: int, left: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if 0 <= r < size and 0 <= c < size:
                    in_box = 0 <= dr <= 6 and 0 <= dc <= 6
                    border = dr in (0, 6) or dc in (0, 6)
                    core = 2 <= dr <= 4 and 2 <= dc <= 4
                    set_fn(r, c, in_box and (border or core))

    place_finder(0, 0)
    place_finder(0, size - 7)
    place_finder(size - 7, 0)

    for i in range(8, size - 8):
        set_fn(6, i, i % 2 == 0)
        set_fn(i, 6, i % 2 == 0)

    for cr in _QR_SPECS[ver][6]:
        for cc in _QR_SPECS[ver][6]:
            if res[cr][cc]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    set_fn(cr + dr, cc + dc, max(abs(dr), abs(dc)) != 1)

    set_fn(4 * ver + 9, 8, True)
    for i in range(9):
        if i != 6:
            res[8][i] = True
            res[i][8] = True
    for i in range(8):
        res[8][size - 1 - i] = True
        res[size - 1 - i][8] = True

    if ver >= 7:
        vbits = _qr_version_bits(ver)
        for i in range(18):
            bit = bool((vbits >> i) & 1)
            a = size - 11 + (i % 3)
            b = i // 3
            set_fn(a, b, bit)
            set_fn(b, a, bit)

    bits: list[bool] = []
    for cw in final_cw:
        for s in range(7, -1, -1):
            bits.append(bool((cw >> s) & 1))

    idx = 0
    col = size - 1
    up = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if up else range(size)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not res[r][c]:
                    b = bits[idx] if idx < len(bits) else False
                    idx += 1
                    if (r + c) % 2 == 0:
                        b = not b
                    mat[r][c] = b
        col -= 2
        up = not up

    fbits = _qr_format_bits(0)
    tl_coords = [
        (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
        (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8),
    ]
    sp_coords = [
        (size - 1, 8), (size - 2, 8), (size - 3, 8), (size - 4, 8),
        (size - 5, 8), (size - 6, 8), (size - 7, 8),
        (8, size - 8), (8, size - 7), (8, size - 6), (8, size - 5),
        (8, size - 4), (8, size - 3), (8, size - 2), (8, size - 1),
    ]
    for pos in range(15):
        bit = bool((fbits >> (14 - pos)) & 1)
        r1, c1 = tl_coords[pos]
        r2, c2 = sp_coords[pos]
        mat[r1][c1] = bit
        mat[r2][c2] = bit

    return mat


def generate_qr_svg(text: str, box_size: int = 4, border: int = 3) -> str:
    mat = generate_qr_matrix(text)
    dim = len(mat) + 2 * border
    px = dim * box_size
    rects = []
    for r, row in enumerate(mat):
        for c, dark in enumerate(row):
            if dark:
                x = (c + border) * box_size
                y = (r + border) * box_size
                rects.append(f'<rect x="{x}" y="{y}" width="{box_size}" height="{box_size}" fill="#0f172a"/>')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {px} {px}" '
        f'width="{px}" height="{px}" shape-rendering="crispEdges">'
        f'<rect width="100%" height="100%" fill="#ffffff"/>'
        f'{"".join(rects)}</svg>'
    )


# ============================================================================
# 2. PURE-PYTHON VECTOR PDF GENERATOR WITH EMBEDDED UPI QR CODE
# ============================================================================
def _pdf_escape(s: str) -> str:
    ascii_safe = s.encode("latin-1", errors="replace").decode("latin-1")
    return ascii_safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def generate_invoice_pdf_bytes(inv: dict, items: list[dict], party: dict, shop: dict) -> bytes:
    w, h = 595.28, 841.89  # A4 points
    ops: list[str] = []

    ops.append("0.059 0.090 0.165 rg")
    ops.append(f"0 {h - 102:.2f} {w:.2f} 102 re f")

    ops.append("1 1 1 rg")
    ops.append(f"BT /F2 16 Tf 45 {h - 38:.2f} Td ({_pdf_escape(shop['shop_name'])}) Tj ET")
    ops.append(f"BT /F1 9 Tf 45 {h - 55:.2f} Td ({_pdf_escape(shop['address'])}) Tj ET")
    ops.append(f"BT /F1 9 Tf 45 {h - 70:.2f} Td (GSTIN: {_pdf_escape(shop['gstin'])}  |  Phone: {_pdf_escape(shop['phone'])}) Tj ET")
    ops.append(f"BT /F1 9 Tf 45 {h - 85:.2f} Td (Shop UPI ID: {_pdf_escape(shop['upi_id'])}) Tj ET")

    doc_title = "GST TAX INVOICE" if inv["invoice_type"] == "SALE" else "AGENCY PURCHASE VOUCHER"
    ops.append(f"BT /F2 12 Tf 360 {h - 38:.2f} Td ({_pdf_escape(doc_title)}) Tj ET")
    ops.append(f"BT /F1 9 Tf 360 {h - 55:.2f} Td (Invoice No: {_pdf_escape(inv['invoice_number'])}) Tj ET")
    ops.append(f"BT /F1 9 Tf 360 {h - 70:.2f} Td (Date: {_pdf_escape(inv['created_at'][:10])}) Tj ET")
    ops.append(f"BT /F1 9 Tf 360 {h - 85:.2f} Td (Status: {_pdf_escape(inv['status'])}) Tj ET")

    y = h - 130
    ops.append("0.059 0.090 0.165 rg")
    lbl = "Billed To (Buyer):" if inv["invoice_type"] == "SALE" else "Purchased From (Agency):"
    ops.append(f"BT /F2 9 Tf 45 {y:.2f} Td ({lbl}) Tj ET")
    ops.append(f"BT /F2 11 Tf 45 {y - 16:.2f} Td ({_pdf_escape(party['name'])}) Tj ET")
    party_upi_str = f"  |  UPI: {party['upi_id']}" if party.get("upi_id") else ""
    ops.append(
        f"BT /F1 9 Tf 45 {y - 31:.2f} Td (Phone: {_pdf_escape(party['phone'])}  |  GSTIN: {_pdf_escape(party.get('gstin') or 'Unregistered')} (State {_pdf_escape(party['state_code'])}){_pdf_escape(party_upi_str)}) Tj ET"
    )

    if inv["eway_bill_required"]:
        ops.append("0.996 0.886 0.886 rg")
        ops.append(f"375 {y - 24:.2f} 175 20 re f")
        ops.append("0.725 0.110 0.110 rg")
        ops.append(f"BT /F2 8 Tf 384 {y - 17:.2f} Td (E-WAY BILL REQUIRED > Rs 50,000) Tj ET")

    y -= 58
    ops.append("0.886 0.910 0.941 rg")
    ops.append(f"45 {y - 6:.2f} {w - 90:.2f} 22 re f")
    ops.append("0.059 0.090 0.165 rg")
    ops.append(f"BT /F2 8.5 Tf 50 {y + 2:.2f} Td (Item Description) Tj ET")
    ops.append(f"BT /F2 8.5 Tf 215 {y + 2:.2f} Td (HSN) Tj ET")
    ops.append(f"BT /F2 8.5 Tf 260 {y + 2:.2f} Td (Qty) Tj ET")
    ops.append(f"BT /F2 8.5 Tf 345 {y + 2:.2f} Td (Rate) Tj ET")
    ops.append(f"BT /F2 8.5 Tf 395 {y + 2:.2f} Td (GST) Tj ET")
    ops.append(f"BT /F2 8.5 Tf 435 {y + 2:.2f} Td (Taxable) Tj ET")
    ops.append(f"BT /F2 8.5 Tf 495 {y + 2:.2f} Td (Total) Tj ET")

    y -= 22
    for it in items:
        ops.append("0.059 0.090 0.165 rg")
        ops.append(f"BT /F1 8.5 Tf 50 {y:.2f} Td ({_pdf_escape(it['product_name'][:30])}) Tj ET")
        ops.append(f"BT /F1 8.5 Tf 215 {y:.2f} Td ({_pdf_escape(it['hsn_code'])}) Tj ET")
        ops.append(f"BT /F1 8.5 Tf 260 {y:.2f} Td ({it['qty']:g} {it['unit_type']} ({it['base_units_total']:g})) Tj ET")
        ops.append(f"BT /F1 8.5 Tf 345 {y:.2f} Td ({it['unit_price']:,.2f}) Tj ET")
        ops.append(f"BT /F1 8.5 Tf 395 {y:.2f} Td ({it['gst_rate']:.0f}%) Tj ET")
        ops.append(f"BT /F1 8.5 Tf 435 {y:.2f} Td ({it['taxable_value']:,.2f}) Tj ET")
        ops.append(f"BT /F2 8.5 Tf 495 {y:.2f} Td ({it['line_total']:,.2f}) Tj ET")
        ops.append("0.886 0.910 0.941 RG 0.5 w")
        ops.append(f"45 {y - 7:.2f} m {w - 45:.2f} {y - 7:.2f} l S")
        y -= 20

    y -= 20
    due = max(round(inv["grand_total"] - inv["amount_paid"], 2), 0.0)
    qr_amt = due if due > 0 else inv["grand_total"]

    # Determine payee UPI ID: Owner UPI for SALE, Agency UPI for PURCHASE
    if inv["invoice_type"] == "PURCHASE":
        payee_upi = (party.get("upi_id") or "").strip()
        payee_name = party["name"]
        qr_title = f"Pay Agency ({payee_name}) via UPI"
    else:
        payee_upi = (shop.get("upi_id") or "").strip()
        payee_name = shop["shop_name"]
        qr_title = "Scan & Pay via UPI"

    ops.append("0.059 0.090 0.165 rg")
    if payee_upi:
        upi_uri = build_upi_link(qr_amt, inv["invoice_number"], payee_upi, payee_name)
        ops.append(f"BT /F2 9 Tf 45 {y:.2f} Td ({_pdf_escape(qr_title)}) Tj ET")
        matrix = generate_qr_matrix(upi_uri)
        n = len(matrix)
        qr_size = 86.0
        cell = qr_size / (n + 4)
        qr_x, qr_y = 45.0, y - 94.0
        for r, row in enumerate(matrix):
            for c, dark in enumerate(row):
                if dark:
                    rx = qr_x + (c + 2) * cell
                    ry = qr_y + qr_size - (r + 3) * cell
                    ops.append(f"{rx:.2f} {ry:.2f} {cell + 0.15:.2f} {cell + 0.15:.2f} re f")
        ops.append(f"BT /F1 8 Tf 45 {qr_y - 12:.2f} Td (UPI: {_pdf_escape(payee_upi)} | Rs {qr_amt:,.2f}) Tj ET")
    else:
        ops.append(f"BT /F2 9 Tf 45 {y:.2f} Td (Agency UPI ID not set — add in Digital Khata) Tj ET")

    ty = y
    ops.append(f"BT /F1 9.5 Tf 365 {ty:.2f} Td (Taxable Subtotal:) Tj ET")
    ops.append(f"BT /F1 9.5 Tf 475 {ty:.2f} Td (Rs {inv['subtotal']:,.2f}) Tj ET")
    ty -= 16
    if inv["is_interstate"]:
        ops.append(f"BT /F1 9.5 Tf 365 {ty:.2f} Td (IGST (Inter-State):) Tj ET")
        ops.append(f"BT /F1 9.5 Tf 475 {ty:.2f} Td (Rs {inv['igst_amount']:,.2f}) Tj ET")
        ty -= 16
    else:
        ops.append(f"BT /F1 9.5 Tf 365 {ty:.2f} Td (CGST:) Tj ET")
        ops.append(f"BT /F1 9.5 Tf 475 {ty:.2f} Td (Rs {inv['cgst_amount']:,.2f}) Tj ET")
        ty -= 16
        ops.append(f"BT /F1 9.5 Tf 365 {ty:.2f} Td (SGST:) Tj ET")
        ops.append(f"BT /F1 9.5 Tf 475 {ty:.2f} Td (Rs {inv['sgst_amount']:,.2f}) Tj ET")
        ty -= 16

    ops.append(f"BT /F2 11 Tf 365 {ty:.2f} Td (Grand Total:) Tj ET")
    ops.append(f"BT /F2 11 Tf 475 {ty:.2f} Td (Rs {inv['grand_total']:,.2f}) Tj ET")
    ty -= 17
    ops.append(f"BT /F1 9.5 Tf 365 {ty:.2f} Td (Amount Paid:) Tj ET")
    ops.append(f"BT /F1 9.5 Tf 475 {ty:.2f} Td (Rs {inv['amount_paid']:,.2f}) Tj ET")
    ty -= 17
    if due > 0:
        ops.append("0.725 0.110 0.110 rg")
    else:
        ops.append("0.082 0.502 0.239 rg")
    ops.append(f"BT /F2 10.5 Tf 365 {ty:.2f} Td (Balance Due:) Tj ET")
    ops.append(f"BT /F2 10.5 Tf 475 {ty:.2f} Td (Rs {due:,.2f}) Tj ET")

    ops.append("0.392 0.455 0.545 rg")
    ops.append("BT /F1 8 Tf 165 36 Td (Generated by VyaparFlow OS  |  Computer-generated GST Tax Invoice) Tj ET")

    stream = "\n".join(ops).encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 595.28 841.89] /Contents 4 0 R /Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1") + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        b"6 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >> endobj\n",
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(pdf))
        pdf.extend(obj)
    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objs) + 1}\n".encode("latin-1"))
    pdf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    pdf.extend(
        f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    return bytes(pdf)


# ============================================================================
# 3. SECURITY & JWT AUTH HELPERS
# ============================================================================
def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return f"pbkdf2_sha256${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, salt_b64, dk_b64 = stored_hash.split("$", 2)
        if algo != "pbkdf2_sha256":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(dk_b64)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    return base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4))


def create_access_token(user_id: int, shop_id: int, role: str) -> str:
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = _b64url_encode(
        json.dumps(
            {
                "sub": str(user_id),
                "shop_id": shop_id,
                "role": role,
                "exp": int(time.time()) + TOKEN_TTL_SECONDS,
            }
        ).encode()
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    sig = hmac.new(JWT_SECRET.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> dict | None:
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        header_b64, payload_b64, sig_b64 = parts
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(JWT_SECRET.encode("utf-8"), signing_input, hashlib.sha256).digest()
        if not hmac.compare_digest(expected_sig, _b64url_decode(sig_b64)):
            return None
        payload = json.loads(_b64url_decode(payload_b64))
        if payload.get("exp", 0) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


# ============================================================================
# 4. SQLITE DATABASE INITIALIZATION (ZERO DEMO DATA)
# ============================================================================
def get_conn() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def init_db() -> None:
    con = get_conn()
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS shops (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            shop_name TEXT NOT NULL,
            gstin TEXT NOT NULL,
            state_code TEXT NOT NULL DEFAULT '37',
            address TEXT NOT NULL,
            phone TEXT NOT NULL,
            upi_id TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            phone TEXT,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'OWNER',
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS parties (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            party_type TEXT NOT NULL DEFAULT 'CUSTOMER',
            phone TEXT NOT NULL,
            upi_id TEXT,
            gstin TEXT,
            state_code TEXT NOT NULL DEFAULT '37',
            address TEXT,
            opening_balance REAL NOT NULL DEFAULT 0.0,
            credit_limit REAL NOT NULL DEFAULT 100000.0,
            credit_days INTEGER NOT NULL DEFAULT 30,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS stock_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
            sku TEXT NOT NULL,
            name TEXT NOT NULL,
            hsn_code TEXT NOT NULL DEFAULT '1512',
            gst_rate REAL NOT NULL DEFAULT 5.0,
            base_unit TEXT NOT NULL DEFAULT 'kg',
            pack_unit TEXT NOT NULL DEFAULT 'bag',
            units_per_pack REAL NOT NULL DEFAULT 1.0,
            stock_in_base_units REAL NOT NULL DEFAULT 0.0,
            reorder_level REAL NOT NULL DEFAULT 10.0,
            purchase_price REAL NOT NULL DEFAULT 0.0,
            wholesale_price REAL NOT NULL DEFAULT 0.0,
            UNIQUE(shop_id, sku)
        );

        CREATE TABLE IF NOT EXISTS invoices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
            created_by_user_id INTEGER REFERENCES users(id),
            invoice_number TEXT NOT NULL,
            invoice_type TEXT NOT NULL DEFAULT 'SALE',
            party_id INTEGER NOT NULL REFERENCES parties(id),
            subtotal REAL NOT NULL DEFAULT 0.0,
            cgst_amount REAL NOT NULL DEFAULT 0.0,
            sgst_amount REAL NOT NULL DEFAULT 0.0,
            igst_amount REAL NOT NULL DEFAULT 0.0,
            grand_total REAL NOT NULL DEFAULT 0.0,
            amount_paid REAL NOT NULL DEFAULT 0.0,
            is_interstate INTEGER NOT NULL DEFAULT 0,
            eway_bill_required INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'UNPAID',
            due_date TEXT,
            created_at TEXT NOT NULL,
            UNIQUE(shop_id, invoice_number)
        );

        CREATE TABLE IF NOT EXISTS invoice_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
            product_id INTEGER NOT NULL REFERENCES stock_items(id),
            product_name TEXT NOT NULL,
            hsn_code TEXT NOT NULL,
            gst_rate REAL NOT NULL,
            qty REAL NOT NULL,
            unit_type TEXT NOT NULL DEFAULT 'pack',
            base_units_total REAL NOT NULL,
            unit_price REAL NOT NULL,
            taxable_value REAL NOT NULL,
            tax_amount REAL NOT NULL,
            line_total REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS ledger_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
            party_id INTEGER NOT NULL REFERENCES parties(id) ON DELETE CASCADE,
            invoice_id INTEGER REFERENCES invoices(id),
            entry_type TEXT NOT NULL,
            amount REAL NOT NULL,
            payment_mode TEXT NOT NULL DEFAULT 'CREDIT_BILL',
            notes TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS stock_movements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
            product_id INTEGER NOT NULL REFERENCES stock_items(id) ON DELETE CASCADE,
            change_qty REAL NOT NULL,
            reason TEXT NOT NULL,
            reference_invoice_id INTEGER REFERENCES invoices(id),
            created_at TEXT NOT NULL
        );
        """
    )
    # Safe migration if user already had an older vyaparflow.db without parties.upi_id
    cols = [r["name"] for r in con.execute("PRAGMA table_info(parties)").fetchall()]
    if "upi_id" not in cols:
        con.execute("ALTER TABLE parties ADD COLUMN upi_id TEXT")
    con.commit()
    con.close()


# ============================================================================
# 5. BUSINESS DOMAIN LOGIC (GST, LEDGER, AI SCANNER, VOICE PARSER)
# ============================================================================
def get_state_code(gstin: str | None, fallback: str = "37") -> str:
    if gstin and len(gstin.strip()) >= 2 and gstin.strip()[:2].isdigit():
        return gstin.strip()[:2]
    return fallback


def build_upi_link(amount: float, note: str, upi_id: str, payee_name: str) -> str:
    payable = max(round(amount, 2), 0.0)
    return f"upi://pay?pa={quote(upi_id)}&pn={quote(payee_name)}&am={payable:.2f}&cu=INR&tn={quote(note)}"


def compute_party_balance(con: sqlite3.Connection, party: dict) -> float:
    rows = con.execute("SELECT entry_type, amount FROM ledger_entries WHERE party_id = ?", (party["id"],)).fetchall()
    debits = sum(r["amount"] for r in rows if r["entry_type"] == "DEBIT")
    credits = sum(r["amount"] for r in rows if r["entry_type"] == "CREDIT")
    if party["party_type"] == "CUSTOMER":
        return round(float(party.get("opening_balance", 0.0)) + debits - credits, 2)
    return round(float(party.get("opening_balance", 0.0)) + credits - debits, 2)


def compute_oldest_unpaid_days(con: sqlite3.Connection, party_id: int) -> int:
    row = con.execute(
        "SELECT created_at FROM invoices WHERE party_id = ? AND status != 'PAID' ORDER BY created_at ASC LIMIT 1",
        (party_id,),
    ).fetchone()
    if not row:
        return 0
    created = datetime.fromisoformat(row["created_at"])
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return max((datetime.now(timezone.utc) - created).days, 0)


def build_whatsapp_url(party: dict, balance: float, shop_name: str, upi_id: str) -> str:
    clean_phone = "".join(ch for ch in party["phone"] if ch.isdigit())
    msg = (
        f"Namaste {party['name']}, reminder from {shop_name}: "
        f"Your pending wholesale balance is Rs {balance:,.2f}. "
        f"Please pay via UPI ID {upi_id}. Thank you!"
    )
    return f"https://wa.me/{clean_phone}?text={quote(msg)}"


def serialize_party(con: sqlite3.Connection, p_row: sqlite3.Row, shop: dict) -> dict:
    p = dict(p_row)
    bal = compute_party_balance(con, p)
    age = compute_oldest_unpaid_days(con, p["id"]) if bal > 0 else 0
    limit = float(p["credit_limit"])
    return {
        **p,
        "upi_id": p.get("upi_id") or "",
        "net_balance": bal,
        "oldest_due_days": age,
        "credit_utilization_pct": round((bal / limit) * 100, 1) if limit > 0 else 0.0,
        "whatsapp_url": build_whatsapp_url(p, bal, shop["shop_name"], shop["upi_id"]) if bal > 0 else None,
    }


def serialize_stock(row: sqlite3.Row) -> dict:
    item = dict(row)
    upp = max(float(item["units_per_pack"]), 0.0001)
    total_units = round(float(item["stock_in_base_units"]), 3)
    pp = float(item["purchase_price"])
    wp = float(item["wholesale_price"])
    margin = round(((wp - pp) / pp) * 100, 1) if pp > 0 else 0.0
    packs_avail = int(total_units // upp) if upp >= 1 else 0
    loose_units = round(total_units - (packs_avail * upp), 3) if upp >= 1 else total_units
    return {
        **item,
        "packs_available": packs_avail,
        "loose_units": loose_units,
        "is_low_stock": total_units <= float(item["reorder_level"]),
        "pack_wholesale_price": round(wp * upp, 2),
        "margin_pct": margin,
        "stock_value": round(total_units * pp, 2),
    }


def serialize_invoice(con: sqlite3.Connection, inv_row: sqlite3.Row, party: dict, shop: dict) -> dict:
    inv = dict(inv_row)
    inv["is_interstate"] = bool(inv["is_interstate"])
    inv["eway_bill_required"] = bool(inv["eway_bill_required"])
    due = max(round(inv["grand_total"] - inv["amount_paid"], 2), 0.0)
    items = [
        dict(r)
        for r in con.execute("SELECT * FROM invoice_items WHERE invoice_id = ?", (inv["id"],)).fetchall()
    ]
    is_purchase = inv["invoice_type"] == "PURCHASE"
    payee_upi = (party.get("upi_id") or "").strip() if is_purchase else (shop.get("upi_id") or "").strip()
    payee_name = party["name"] if is_purchase else shop["shop_name"]
    upi_link = (
        build_upi_link(due if due > 0 else inv["grand_total"], f"Invoice {inv['invoice_number']}", payee_upi, payee_name)
        if payee_upi
        else None
    )
    return {
        **inv,
        "party_name": party["name"],
        "party_upi_id": (party.get("upi_id") or "").strip(),
        "payee_upi_id": payee_upi,
        "payee_name": payee_name,
        "balance_due": due,
        "upi_link": upi_link,
        "pdf_url": f"/api/invoice/{inv['id']}/pdf",
        "print_url": f"/api/invoice/{inv['id']}/print",
        "qr_url": f"/api/invoice/{inv['id']}/qr.svg" if payee_upi else None,
        "items": items,
    }


def compute_credit_ageing(con: sqlite3.Connection, shop_id: int, shop: dict) -> dict:
    now = datetime.now(timezone.utc)
    buckets = {"0_30_days": 0.0, "31_60_days": 0.0, "60_plus_days": 0.0}
    overdue = []
    customers = con.execute("SELECT * FROM parties WHERE shop_id = ? AND party_type = 'CUSTOMER'", (shop_id,)).fetchall()
    for c_row in customers:
        cust = dict(c_row)
        bal = compute_party_balance(con, cust)
        if bal <= 0:
            continue
        unpaid = con.execute(
            "SELECT * FROM invoices WHERE party_id = ? AND shop_id = ? AND status != 'PAID' AND invoice_type = 'SALE' ORDER BY created_at ASC",
            (cust["id"], shop_id),
        ).fetchall()
        oldest_days = 0
        for inv in unpaid:
            created = datetime.fromisoformat(inv["created_at"])
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            days = max((now - created).days, 0)
            oldest_days = max(oldest_days, days)
            due = max(round(inv["grand_total"] - inv["amount_paid"], 2), 0.0)
            if days <= 30:
                buckets["0_30_days"] = round(buckets["0_30_days"] + due, 2)
            elif days <= 60:
                buckets["31_60_days"] = round(buckets["31_60_days"] + due, 2)
            else:
                buckets["60_plus_days"] = round(buckets["60_plus_days"] + due, 2)

        overdue.append(
            {
                "party_id": cust["id"],
                "name": cust["name"],
                "phone": cust["phone"],
                "balance_due": bal,
                "oldest_due_days": oldest_days,
                "risk_level": "HIGH" if oldest_days > 60 else ("MEDIUM" if oldest_days > 30 else "NORMAL"),
                "whatsapp_url": build_whatsapp_url(cust, bal, shop["shop_name"], shop["upi_id"]),
            }
        )
    overdue.sort(key=lambda x: x["oldest_due_days"], reverse=True)
    return {"buckets": buckets, "customers": overdue}


def create_invoice_record(con: sqlite3.Connection, shop_id: int, user_id: int, payload: dict) -> dict:
    shop = dict(con.execute("SELECT * FROM shops WHERE id = ?", (shop_id,)).fetchone())
    party_row = con.execute("SELECT * FROM parties WHERE id = ? AND shop_id = ?", (int(payload["party_id"]), shop_id)).fetchone()
    if not party_row:
        raise ValueError("Customer/Agency not found")
    party = dict(party_row)

    inv_type = str(payload.get("invoice_type", "SALE")).strip().upper()
    custom_no = (payload.get("invoice_number") or "").strip()
    if custom_no:
        if con.execute("SELECT id FROM invoices WHERE shop_id = ? AND invoice_number = ?", (shop_id, custom_no)).fetchone():
            raise ValueError("Invoice number already exists")
        invoice_number = custom_no
    else:
        prefix = "VF" if inv_type == "SALE" else "PUR"
        seq = con.execute("SELECT COUNT(*) FROM invoices WHERE shop_id = ?", (shop_id,)).fetchone()[0] + 1001
        invoice_number = f"{prefix}-{shop_id}-{seq}"
        while con.execute("SELECT id FROM invoices WHERE shop_id = ? AND invoice_number = ?", (shop_id, invoice_number)).fetchone():
            seq += 1
            invoice_number = f"{prefix}-{shop_id}-{seq}"

    items_in = payload.get("items") or []
    if not items_in:
        raise ValueError("At least one product line item is required")

    requested_units: dict[int, float] = defaultdict(float)
    prepared = []
    subtotal = 0.0
    total_tax = 0.0

    for raw_it in items_in:
        pid = int(raw_it["product_id"])
        qty = round(float(raw_it["qty"]), 3)
        if qty <= 0:
            raise ValueError("Quantity must be greater than zero")
        unit_type = str(raw_it.get("unit_type", "pack")).strip().lower()
        prod_row = con.execute("SELECT * FROM stock_items WHERE id = ? AND shop_id = ?", (pid, shop_id)).fetchone()
        if not prod_row:
            raise ValueError(f"Product ID {pid} not found")
        prod = dict(prod_row)
        default_price = prod["wholesale_price"] if inv_type == "SALE" else prod["purchase_price"]
        unit_price = float(raw_it["unit_price"]) if raw_it.get("unit_price") not in (None, "") else float(default_price)

        base_units = round(qty * float(prod["units_per_pack"]), 3) if unit_type == "pack" else qty
        taxable = round(base_units * unit_price, 2)
        tax_amt = round(taxable * (float(prod["gst_rate"]) / 100.0), 2)
        line_total = round(taxable + tax_amt, 2)

        if inv_type == "SALE":
            requested_units[pid] = round(requested_units[pid] + base_units, 3)
            if float(prod["stock_in_base_units"]) + 1e-6 < requested_units[pid]:
                raise ValueError(
                    f"Insufficient stock for {prod['name']}. Available: {prod['stock_in_base_units']:g} {prod['base_unit']}, Requested: {requested_units[pid]:g}"
                )

        subtotal = round(subtotal + taxable, 2)
        total_tax = round(total_tax + tax_amt, 2)
        prepared.append((prod, qty, unit_type, base_units, unit_price, taxable, tax_amt, line_total))

    seller_state = get_state_code(shop["gstin"], "37")
    buyer_state = get_state_code(party.get("gstin"), party.get("state_code") or seller_state)
    is_interstate = seller_state != buyer_state
    if is_interstate:
        cgst, sgst, igst = 0.0, 0.0, total_tax
    else:
        cgst = round(total_tax / 2.0, 2)
        sgst = round(total_tax - cgst, 2)
        igst = 0.0

    grand_total = round(subtotal + total_tax, 2)
    eway_req = grand_total > 50000.0
    amount_paid = round(min(max(float(payload.get("amount_paid", 0.0)), 0.0), grand_total), 2)
    payment_mode = str(payload.get("payment_mode", "UPI")).strip().upper()
    status = "PAID" if amount_paid >= grand_total else ("PARTIAL" if amount_paid > 0 else "UNPAID")

    credit_warning = None
    if inv_type == "SALE":
        cur_bal = compute_party_balance(con, party)
        projected = round(cur_bal + (grand_total - amount_paid), 2)
        if projected > float(party["credit_limit"]):
            credit_warning = f"Credit limit exceeded! Projected due Rs {projected:,.2f} > limit Rs {party['credit_limit']:,.2f}"

    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    due_iso = (now + timedelta(days=int(party["credit_days"]))).isoformat()

    inv_cur = con.execute(
        "INSERT INTO invoices(shop_id, created_by_user_id, invoice_number, invoice_type, party_id, subtotal, cgst_amount, sgst_amount, igst_amount, grand_total, amount_paid, is_interstate, eway_bill_required, status, due_date, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (shop_id, user_id, invoice_number, inv_type, party["id"], subtotal, cgst, sgst, igst, grand_total, amount_paid, int(is_interstate), int(eway_req), status, due_iso, now_iso),
    )
    inv_id = inv_cur.lastrowid

    for prod, qty, unit_type, base_units, unit_price, taxable, tax_amt, line_total in prepared:
        con.execute(
            "INSERT INTO invoice_items(invoice_id, product_id, product_name, hsn_code, gst_rate, qty, unit_type, base_units_total, unit_price, taxable_value, tax_amount, line_total) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (inv_id, prod["id"], prod["name"], prod["hsn_code"], prod["gst_rate"], qty, unit_type, base_units, unit_price, taxable, tax_amt, line_total),
        )
        delta = round(-base_units if inv_type == "SALE" else base_units, 3)
        con.execute("UPDATE stock_items SET stock_in_base_units = ROUND(stock_in_base_units + ?, 3) WHERE id = ?", (delta, prod["id"]))
        con.execute(
            "INSERT INTO stock_movements(shop_id, product_id, change_qty, reason, reference_invoice_id, created_at) VALUES(?,?,?,?,?,?)",
            (shop_id, prod["id"], delta, inv_type, inv_id, now_iso),
        )

    if inv_type == "SALE":
        con.execute(
            "INSERT INTO ledger_entries(shop_id, party_id, invoice_id, entry_type, amount, payment_mode, notes, created_at) VALUES(?,?,?,?,?,?,?,?)",
            (shop_id, party["id"], inv_id, "DEBIT", grand_total, "CREDIT_BILL", f"Tax Invoice {invoice_number}", now_iso),
        )
        if amount_paid > 0:
            con.execute(
                "INSERT INTO ledger_entries(shop_id, party_id, invoice_id, entry_type, amount, payment_mode, notes, created_at) VALUES(?,?,?,?,?,?,?,?)",
                (shop_id, party["id"], inv_id, "CREDIT", amount_paid, payment_mode, f"Payment received on {invoice_number}", now_iso),
            )
    else:
        con.execute(
            "INSERT INTO ledger_entries(shop_id, party_id, invoice_id, entry_type, amount, payment_mode, notes, created_at) VALUES(?,?,?,?,?,?,?,?)",
            (shop_id, party["id"], inv_id, "CREDIT", grand_total, "CREDIT_BILL", f"Agency Purchase {invoice_number}", now_iso),
        )
        if amount_paid > 0:
            con.execute(
                "INSERT INTO ledger_entries(shop_id, party_id, invoice_id, entry_type, amount, payment_mode, notes, created_at) VALUES(?,?,?,?,?,?,?,?)",
                (shop_id, party["id"], inv_id, "DEBIT", amount_paid, payment_mode, f"Paid to agency on {invoice_number}", now_iso),
            )

    inv_row = con.execute("SELECT * FROM invoices WHERE id = ?", (inv_id,)).fetchone()
    res = serialize_invoice(con, inv_row, party, shop)
    res["credit_warning"] = credit_warning
    return res


def render_printable_html(inv: dict, items: list[dict], party: dict, shop: dict) -> str:
    doc_title = "GST TAX INVOICE" if inv["invoice_type"] == "SALE" else "AGENCY PURCHASE VOUCHER"
    party_label = "Billed To (Buyer)" if inv["invoice_type"] == "SALE" else "Purchased From (Agency)"
    due = max(round(inv["grand_total"] - inv["amount_paid"], 2), 0.0)
    qr_amt = due if due > 0 else inv["grand_total"]

    is_purchase = inv["invoice_type"] == "PURCHASE"
    payee_upi = (party.get("upi_id") or "").strip() if is_purchase else (shop.get("upi_id") or "").strip()
    payee_name = party["name"] if is_purchase else shop["shop_name"]

    if payee_upi:
        upi_uri = build_upi_link(qr_amt, f"Invoice {inv['invoice_number']}", payee_upi, payee_name)
        qr_svg = generate_qr_svg(upi_uri, box_size=4, border=3)
        qr_box_html = (
            "<div style='border:1px solid #e2e8f0;border-radius:10px;padding:12px;text-align:center;background:#f8fafc'>"
            f"<div style='font-weight:700;font-size:12px;margin-bottom:6px'>{'Pay Agency via UPI' if is_purchase else 'Scan &amp; Pay via UPI'}</div>{qr_svg}"
            f"<div style='font-size:11px;margin-top:6px'><strong>{html.escape(payee_upi)}</strong></div>"
            f"<div style='font-size:11px;color:#475569'>Amount: Rs {qr_amt:,.2f}</div></div>"
        )
    else:
        qr_box_html = (
            "<div style='border:1px dashed #cbd5e1;border-radius:10px;padding:14px;text-align:center;background:#f8fafc;max-width:230px'>"
            "<div style='font-weight:700;font-size:12px;color:#b45309'>Agency UPI ID Not Configured</div>"
            "<div style='font-size:11px;color:#64748b;margin-top:4px'>Add the agency's UPI ID in Digital Khata to display their payment QR code.</div></div>"
        )

    rows_html = []
    for idx, it in enumerate(items, 1):
        rows_html.append(
            f"<tr><td>{idx}</td><td><strong>{html.escape(it['product_name'])}</strong></td>"
            f"<td>{html.escape(it['hsn_code'])}</td>"
            f"<td style='text-align:right'>{it['qty']:g} {html.escape(it['unit_type'])} ({it['base_units_total']:g})</td>"
            f"<td style='text-align:right'>Rs {it['unit_price']:,.2f}</td>"
            f"<td style='text-align:right'>{it['gst_rate']:.0f}%</td>"
            f"<td style='text-align:right'>Rs {it['taxable_value']:,.2f}</td>"
            f"<td style='text-align:right'><strong>Rs {it['line_total']:,.2f}</strong></td></tr>"
        )

    tax_html = (
        f"<tr><td>IGST (Inter-State)</td><td style='text-align:right'>Rs {inv['igst_amount']:,.2f}</td></tr>"
        if inv["is_interstate"]
        else f"<tr><td>CGST</td><td style='text-align:right'>Rs {inv['cgst_amount']:,.2f}</td></tr>"
             f"<tr><td>SGST</td><td style='text-align:right'>Rs {inv['sgst_amount']:,.2f}</td></tr>"
    )
    eway_html = (
        "<span style='background:#fee2e2;color:#b91c1c;padding:4px 10px;border-radius:6px;font-weight:700;font-size:12px;'>E-WAY BILL REQUIRED (&gt; Rs 50,000)</span>"
        if inv["eway_bill_required"] else ""
    )
    due_color = "#b91c1c" if due > 0 else "#15803d"
    party_upi_line = f" | UPI: {html.escape(party['upi_id'])}" if party.get("upi_id") else ""

    return (
        f"<!DOCTYPE html><html><head><meta charset='UTF-8'/><title>{html.escape(inv['invoice_number'])}</title>"
        "<style>body{font-family:'Segoe UI',Arial,sans-serif;background:#f1f5f9;margin:0;padding:24px;color:#0f172a;}"
        ".bar{max-width:820px;margin:0 auto 12px;display:flex;justify-content:flex-end;gap:10px;}"
        ".btn{background:#2563eb;color:#fff;border:none;padding:9px 16px;border-radius:8px;font-weight:600;cursor:pointer;text-decoration:none;font-size:13px;}"
        ".sheet{max-width:820px;margin:0 auto;background:#fff;border-radius:12px;overflow:hidden;box-shadow:0 4px 20px rgba(0,0,0,0.08);}"
        ".head{background:#0f172a;color:#fff;padding:22px 26px;display:flex;justify-content:space-between;}"
        ".body{padding:24px 26px;}table{width:100%;border-collapse:collapse;font-size:13px;}"
        "th,td{padding:8px;border-bottom:1px solid #e2e8f0;text-align:left;}th{background:#f8fafc;text-transform:uppercase;font-size:11px;color:#475569;}"
        ".bottom{display:flex;justify-content:space-between;margin-top:20px;align-items:flex-start;}"
        "@media print{body{background:#fff;padding:0;}.bar{display:none;}.sheet{box-shadow:none;}}</style></head><body>"
        f"<div class='bar'><a class='btn' style='background:#0f172a' href='/api/invoice/{inv['id']}/pdf'>Download PDF</a>"
        "<button class='btn' onclick='window.print()'>Print Invoice</button></div>"
        f"<div class='sheet'><div class='head'><div><h1 style='margin:0 0 6px;font-size:21px'>{html.escape(shop['shop_name'])}</h1>"
        f"<div style='font-size:12px;color:#cbd5e1'>{html.escape(shop['address'])}</div>"
        f"<div style='font-size:12px;color:#cbd5e1'>GSTIN: <strong>{html.escape(shop['gstin'])}</strong> | {html.escape(shop['phone'])}</div></div>"
        f"<div style='text-align:right'><div style='color:#93c5fd;font-weight:700;font-size:14px'>{doc_title}</div>"
        f"<div style='font-size:13px;margin-top:4px'>No: <strong>{html.escape(inv['invoice_number'])}</strong></div>"
        f"<div style='font-size:12px;color:#cbd5e1'>Date: {inv['created_at'][:10]} | {inv['status']}</div></div></div>"
        f"<div class='body'><div style='display:flex;justify-content:space-between;margin-bottom:18px'>"
        f"<div><div style='font-size:11px;color:#64748b;text-transform:uppercase;font-weight:700'>{party_label}</div>"
        f"<div style='font-size:15px;font-weight:700;margin-top:3px'>{html.escape(party['name'])}</div>"
        f"<div style='font-size:13px;color:#475569'>GSTIN: {html.escape(party.get('gstin') or 'Unregistered')} (State {html.escape(party['state_code'])}) | Phone: {html.escape(party['phone'])}{party_upi_line}</div></div>"
        f"<div>{eway_html}</div></div>"
        "<table><thead><tr><th>#</th><th>Item</th><th>HSN</th><th style='text-align:right'>Qty</th>"
        "<th style='text-align:right'>Rate</th><th style='text-align:right'>GST</th>"
        "<th style='text-align:right'>Taxable</th><th style='text-align:right'>Total</th></tr></thead>"
        f"<tbody>{''.join(rows_html)}</tbody></table>"
        f"<div class='bottom'>{qr_box_html}"
        "<table style='width:310px'>"
        f"<tr><td>Taxable Subtotal</td><td style='text-align:right'>Rs {inv['subtotal']:,.2f}</td></tr>{tax_html}"
        f"<tr style='font-size:15px;font-weight:800;border-top:2px solid #0f172a'><td>Grand Total</td><td style='text-align:right'>Rs {inv['grand_total']:,.2f}</td></tr>"
        f"<tr><td>Amount Paid</td><td style='text-align:right'>Rs {inv['amount_paid']:,.2f}</td></tr>"
        f"<tr style='font-size:15px;font-weight:800;color:{due_color}'><td>Balance Due</td><td style='text-align:right'>Rs {due:,.2f}</td></tr>"
        "</table></div></div></div></body></html>"
    )


def parse_multipart_upload(content_type: str, body: bytes) -> tuple[bytes | None, str]:
    filename = "agency_bill.jpg"
    file_bytes = None
    m = re.search(r"boundary=([^;]+)", content_type)
    if not m:
        return file_bytes, filename
    boundary = m.group(1).strip().strip('"').encode("latin-1")
    for part in body.split(b"--" + boundary):
        if b"Content-Disposition:" not in part or b"\r\n\r\n" not in part:
            continue
        head_raw, data_raw = part.split(b"\r\n\r\n", 1)
        data = data_raw.rstrip(b"\r\n--")
        head = head_raw.decode("utf-8", errors="replace")
        if 'name="file"' in head:
            fn_m = re.search(r'filename="([^"]+)"', head)
            if fn_m:
                filename = fn_m.group(1)
            file_bytes = data
    return file_bytes, filename


def scan_bill_payload(filename: str, file_bytes: bytes | None) -> dict:
    if GEMINI_API_KEY and file_bytes:
        try:
            mime = "application/pdf" if filename.lower().endswith(".pdf") else "image/jpeg"
            req_body = json.dumps(
                {
                    "contents": [
                        {
                            "parts": [
                                {"inline_data": {"mime_type": mime, "data": base64.b64encode(file_bytes).decode()}},
                                {
                                    "text": (
                                        "Extract Indian wholesale purchase invoice JSON with keys: "
                                        "agency_name, agency_gstin, agency_upi_id, invoice_number, items (list of "
                                        "{sku, name, hsn_code, gst_rate, base_unit, pack_unit, qty_packs, units_per_pack, purchase_price_per_unit})."
                                    )
                                },
                            ]
                        }
                    ],
                    "generationConfig": {"responseMimeType": "application/json"},
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}",
                data=req_body,
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
                text = raw["candidates"][0]["content"]["parts"][0]["text"]
                parsed = json.loads(text)
                parsed["source"] = "gemini_vision"
                return parsed
        except Exception:
            pass

    return {
        "source": "manual_bill_entry",
        "filename": filename,
        "agency_name": "",
        "agency_gstin": "",
        "agency_upi_id": "",
        "invoice_number": "",
        "items": [
            {
                "sku": "",
                "name": "",
                "hsn_code": "1512",
                "gst_rate": 5.0,
                "base_unit": "kg",
                "pack_unit": "bag",
                "qty_packs": 1,
                "units_per_pack": 25,
                "purchase_price_per_unit": 0.0,
            }
        ],
    }


# ============================================================================
# 6. HTTP REQUEST HANDLER & ROUTER
# ============================================================================
class VyaparFlowHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args) -> None:
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {self.address_string()} - {format % args}")

    def _cors_headers(self) -> None:
        origin = self.headers.get("Origin", "*")
        self.send_header("Access-Control-Allow-Origin", origin if origin else "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
        self.send_header("Access-Control-Allow-Credentials", "true")

    def _send_json(self, code: int, data) -> None:
        body = json.dumps(data, default=str).encode("utf-8")
        self.send_response(code)
        self._cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, code: int, body: bytes, content_type: str, extra_headers: dict | None = None) -> None:
        self.send_response(code)
        self._cors_headers()
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length", "0"))
        return self.rfile.read(length) if length > 0 else b""

    def _read_json(self) -> dict:
        raw = self._read_body()
        if not raw:
            return {}
        return json.loads(raw.decode("utf-8"))

    def _auth_user(self, con: sqlite3.Connection) -> dict | None:
        auth = self.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            payload = decode_access_token(auth[7:].strip())
            if payload:
                row = con.execute("SELECT * FROM users WHERE id = ? AND is_active = 1", (int(payload["sub"]),)).fetchone()
                if row:
                    return dict(row)
        return None

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        con = get_conn()
        try:
            if path == "/health":
                return self._send_json(200, {"status": "ok", "project": "VyaparFlow OS Server"})

            # Dynamic UPI QR Code SVG endpoint (used for Agency Pay Modal & Custom UPI QRs)
            if path == "/api/qr.svg":
                upi_id = (qs.get("upi_id", [""])[0]).strip()
                payee = (qs.get("name", ["Merchant"])[0]).strip()
                amt = float(qs.get("amount", ["0"])[0] or 0)
                note = (qs.get("note", ["Wholesale Payment"])[0]).strip()
                if not upi_id:
                    return self._send_json(400, {"detail": "upi_id is required"})
                uri = build_upi_link(amt, note, upi_id, payee)
                return self._send_bytes(200, generate_qr_svg(uri).encode("utf-8"), "image/svg+xml")

            # Invoice QR SVG (Owner UPI for SALE, Agency UPI for PURCHASE)
            m_qr = re.fullmatch(r"/api/invoice/(\d+)/qr\.svg", path)
            if m_qr:
                inv = con.execute("SELECT * FROM invoices WHERE id = ?", (int(m_qr.group(1)),)).fetchone()
                if not inv:
                    return self._send_json(404, {"detail": "Invoice not found"})
                shop = dict(con.execute("SELECT * FROM shops WHERE id = ?", (inv["shop_id"],)).fetchone())
                party = dict(con.execute("SELECT * FROM parties WHERE id = ?", (inv["party_id"],)).fetchone())
                due = max(round(inv["grand_total"] - inv["amount_paid"], 2), 0.0)
                amt = due if due > 0 else inv["grand_total"]
                if inv["invoice_type"] == "PURCHASE":
                    payee_upi = (party.get("upi_id") or "").strip()
                    payee_name = party["name"]
                else:
                    payee_upi = (shop.get("upi_id") or "").strip()
                    payee_name = shop["shop_name"]
                if not payee_upi:
                    return self._send_json(404, {"detail": "UPI ID not configured for this payee"})
                uri = build_upi_link(amt, f"Invoice {inv['invoice_number']}", payee_upi, payee_name)
                return self._send_bytes(200, generate_qr_svg(uri).encode("utf-8"), "image/svg+xml")

            m_print = re.fullmatch(r"/api/invoice/(\d+)/print", path)
            if m_print:
                inv_row = con.execute("SELECT * FROM invoices WHERE id = ?", (int(m_print.group(1)),)).fetchone()
                if not inv_row:
                    return self._send_json(404, {"detail": "Invoice not found"})
                inv = dict(inv_row)
                inv["is_interstate"] = bool(inv["is_interstate"])
                inv["eway_bill_required"] = bool(inv["eway_bill_required"])
                party = dict(con.execute("SELECT * FROM parties WHERE id = ?", (inv["party_id"],)).fetchone())
                shop = dict(con.execute("SELECT * FROM shops WHERE id = ?", (inv["shop_id"],)).fetchone())
                items = [dict(r) for r in con.execute("SELECT * FROM invoice_items WHERE invoice_id = ?", (inv["id"],)).fetchall()]
                return self._send_bytes(200, render_printable_html(inv, items, party, shop).encode("utf-8"), "text/html; charset=utf-8")

            m_pdf = re.fullmatch(r"/api/invoice/(\d+)/pdf", path)
            if m_pdf:
                inv_row = con.execute("SELECT * FROM invoices WHERE id = ?", (int(m_pdf.group(1)),)).fetchone()
                if not inv_row:
                    return self._send_json(404, {"detail": "Invoice not found"})
                inv = dict(inv_row)
                inv["is_interstate"] = bool(inv["is_interstate"])
                inv["eway_bill_required"] = bool(inv["eway_bill_required"])
                party = dict(con.execute("SELECT * FROM parties WHERE id = ?", (inv["party_id"],)).fetchone())
                shop = dict(con.execute("SELECT * FROM shops WHERE id = ?", (inv["shop_id"],)).fetchone())
                items = [dict(r) for r in con.execute("SELECT * FROM invoice_items WHERE invoice_id = ?", (inv["id"],)).fetchall()]
                pdf_data = generate_invoice_pdf_bytes(inv, items, party, shop)
                return self._send_bytes(200, pdf_data, "application/pdf", {"Content-Disposition": f'inline; filename="{inv["invoice_number"]}.pdf"'})

            # Authenticated API routes
            user = self._auth_user(con)
            if not user:
                return self._send_json(401, {"detail": "Authentication required. Please log in."})
            shop_id = user["shop_id"]
            shop = dict(con.execute("SELECT * FROM shops WHERE id = ?", (shop_id,)).fetchone())

            if path == "/api/invoice/export/gstr1":
                sales = con.execute("SELECT * FROM invoices WHERE shop_id = ? AND invoice_type = 'SALE' ORDER BY created_at DESC", (shop_id,)).fetchall()
                pmap = {r["id"]: dict(r) for r in con.execute("SELECT * FROM parties WHERE shop_id = ?", (shop_id,)).fetchall()}
                out = io.StringIO()
                w = csv.writer(out)
                w.writerow(["Invoice Number", "Invoice Date", "Customer Name", "Customer GSTIN", "State Code", "Taxable Value", "CGST", "SGST", "IGST", "Invoice Total", "E-Way Bill Required"])
                for inv in sales:
                    p = pmap.get(inv["party_id"], {})
                    w.writerow([
                        inv["invoice_number"], inv["created_at"][:10], p.get("name", ""),
                        p.get("gstin") or "Unregistered", p.get("state_code", ""),
                        f"{inv['subtotal']:.2f}", f"{inv['cgst_amount']:.2f}", f"{inv['sgst_amount']:.2f}",
                        f"{inv['igst_amount']:.2f}", f"{inv['grand_total']:.2f}",
                        "YES" if inv["eway_bill_required"] else "NO",
                    ])
                return self._send_bytes(200, out.getvalue().encode("utf-8"), "text/csv", {"Content-Disposition": 'attachment; filename="vyaparflow_gstr1_sales.csv"'})

            if path == "/api/auth/me":
                return self._send_json(
                    200,
                    {
                        "access_token": create_access_token(user["id"], shop_id, user["role"]),
                        "token_type": "bearer",
                        "user": {k: user[k] for k in ("id", "full_name", "email", "phone", "role", "shop_id")},
                        "shop": shop,
                    },
                )

            if path == "/api/auth/team":
                rows = con.execute("SELECT id, full_name, email, phone, role, is_active FROM users WHERE shop_id = ?", (shop_id,)).fetchall()
                return self._send_json(200, [dict(r) for r in rows])

            if path == "/api/dashboard/summary":
                today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
                sales = [dict(r) for r in con.execute("SELECT * FROM invoices WHERE shop_id = ? AND invoice_type = 'SALE'", (shop_id,)).fetchall()]
                purchases = [dict(r) for r in con.execute("SELECT * FROM invoices WHERE shop_id = ? AND invoice_type = 'PURCHASE'", (shop_id,)).fetchall()]
                today_sales = round(sum(i["grand_total"] for i in sales if i["created_at"][:10] == today_str), 2)
                today_purchases = round(sum(i["grand_total"] for i in purchases if i["created_at"][:10] == today_str), 2)
                total_sales = round(sum(i["grand_total"] for i in sales), 2)
                total_collected = round(sum(i["amount_paid"] for i in sales), 2)
                total_purchases = round(sum(i["grand_total"] for i in purchases), 2)
                gst_out = round(sum(i["cgst_amount"] + i["sgst_amount"] + i["igst_amount"] for i in sales), 2)
                gst_in = round(sum(i["cgst_amount"] + i["sgst_amount"] + i["igst_amount"] for i in purchases), 2)
                eway_count = sum(1 for i in sales if i["eway_bill_required"])

                customers = [dict(r) for r in con.execute("SELECT * FROM parties WHERE shop_id = ? AND party_type = 'CUSTOMER'", (shop_id,)).fetchall()]
                agencies = [dict(r) for r in con.execute("SELECT * FROM parties WHERE shop_id = ? AND party_type = 'AGENCY'", (shop_id,)).fetchall()]
                rec = round(sum(max(compute_party_balance(con, c), 0.0) for c in customers), 2)
                pay = round(sum(max(compute_party_balance(con, a), 0.0) for a in agencies), 2)

                prods = [dict(r) for r in con.execute("SELECT * FROM stock_items WHERE shop_id = ?", (shop_id,)).fetchall()]
                inv_val = round(sum(p["stock_in_base_units"] * p["purchase_price"] for p in prods), 2)
                low_items = [
                    {
                        "id": p["id"], "sku": p["sku"], "name": p["name"], "pack_unit": p["pack_unit"],
                        "stock_in_base_units": round(float(p["stock_in_base_units"]), 3),
                        "reorder_level": round(float(p["reorder_level"]), 3),
                        "base_unit": p["base_unit"],
                    }
                    for p in prods if float(p["stock_in_base_units"]) <= float(p["reorder_level"])
                ]
                ageing = compute_credit_ageing(con, shop_id, shop)
                return self._send_json(
                    200,
                    {
                        "shop": {"shop_name": shop["shop_name"], "gstin": shop["gstin"], "state_code": get_state_code(shop["gstin"], "37"), "upi_id": shop["upi_id"]},
                        "today_sales": today_sales,
                        "today_purchases": today_purchases,
                        "total_sales": total_sales,
                        "total_collected": total_collected,
                        "total_purchases": total_purchases,
                        "total_gst_output": gst_out,
                        "total_gst_input": gst_in,
                        "net_gst_payable": round(max(gst_out - gst_in, 0.0), 2),
                        "eway_count": eway_count,
                        "total_receivables": rec,
                        "total_payables": pay,
                        "net_working_position": round(rec - pay, 2),
                        "inventory_value": inv_val,
                        "low_stock_count": len(low_items),
                        "low_stock_items": low_items,
                        "invoice_count": len(sales),
                        "ageing": ageing,
                    },
                )

            if path == "/api/dashboard/reports/monthly":
                invs = [dict(r) for r in con.execute("SELECT * FROM invoices WHERE shop_id = ? ORDER BY created_at DESC", (shop_id,)).fetchall()]
                monthly = defaultdict(lambda: {"sales": 0.0, "purchases": 0.0, "gst_out": 0.0, "gst_in": 0.0, "count": 0})
                for i in invs:
                    m = i["created_at"][:7]
                    tax = i["cgst_amount"] + i["sgst_amount"] + i["igst_amount"]
                    if i["invoice_type"] == "SALE":
                        monthly[m]["sales"] = round(monthly[m]["sales"] + i["grand_total"], 2)
                        monthly[m]["gst_out"] = round(monthly[m]["gst_out"] + tax, 2)
                    else:
                        monthly[m]["purchases"] = round(monthly[m]["purchases"] + i["grand_total"], 2)
                        monthly[m]["gst_in"] = round(monthly[m]["gst_in"] + tax, 2)
                    monthly[m]["count"] += 1
                rows = [
                    {
                        "month": m,
                        "sales": monthly[m]["sales"],
                        "purchases": monthly[m]["purchases"],
                        "spread": round(monthly[m]["sales"] - monthly[m]["purchases"], 2),
                        "gst_out": monthly[m]["gst_out"],
                        "gst_in": monthly[m]["gst_in"],
                        "invoice_count": monthly[m]["count"],
                    }
                    for m in sorted(monthly.keys(), reverse=True)
                ]
                return self._send_json(200, rows)

            if path in ("/api/parties", "/api/parties/"):
                ptype = (qs.get("party_type", [""])[0]).strip().upper()
                search = (qs.get("search", [""])[0]).strip().lower()
                if ptype:
                    rows = con.execute("SELECT * FROM parties WHERE shop_id = ? AND party_type = ? ORDER BY name ASC", (shop_id, ptype)).fetchall()
                else:
                    rows = con.execute("SELECT * FROM parties WHERE shop_id = ? ORDER BY name ASC", (shop_id,)).fetchall()
                out = [serialize_party(con, r, shop) for r in rows]
                if search:
                    out = [
                        p for p in out
                        if search in p["name"].lower()
                        or search in p["phone"].lower()
                        or (p.get("gstin") and search in p["gstin"].lower())
                        or (p.get("upi_id") and search in p["upi_id"].lower())
                    ]
                return self._send_json(200, out)

            m_stmt = re.fullmatch(r"/api/parties/(\d+)/statement", path)
            if m_stmt:
                pid = int(m_stmt.group(1))
                prow = con.execute("SELECT * FROM parties WHERE id = ? AND shop_id = ?", (pid, shop_id)).fetchone()
                if not prow:
                    return self._send_json(404, {"detail": "Party not found"})
                party = dict(prow)
                entries = [dict(r) for r in con.execute("SELECT * FROM ledger_entries WHERE party_id = ? AND shop_id = ? ORDER BY created_at ASC, id ASC", (pid, shop_id)).fetchall()]
                invs = [dict(r) for r in con.execute("SELECT * FROM invoices WHERE party_id = ? AND shop_id = ? ORDER BY created_at DESC", (pid, shop_id)).fetchall()]
                running = float(party.get("opening_balance", 0.0))
                timeline = []
                for e in entries:
                    if party["party_type"] == "CUSTOMER":
                        running = round(running + (e["amount"] if e["entry_type"] == "DEBIT" else -e["amount"]), 2)
                    else:
                        running = round(running + (e["amount"] if e["entry_type"] == "CREDIT" else -e["amount"]), 2)
                    timeline.append({
                        "id": e["id"], "date": e["created_at"], "entry_type": e["entry_type"],
                        "amount": e["amount"], "payment_mode": e["payment_mode"], "notes": e["notes"],
                        "running_balance": running,
                    })
                return self._send_json(
                    200,
                    {
                        "party": serialize_party(con, prow, shop),
                        "timeline": list(reversed(timeline)),
                        "invoices": [
                            {
                                "id": i["id"], "invoice_number": i["invoice_number"], "invoice_type": i["invoice_type"],
                                "grand_total": i["grand_total"], "amount_paid": i["amount_paid"],
                                "balance_due": max(round(i["grand_total"] - i["amount_paid"], 2), 0.0),
                                "status": i["status"], "created_at": i["created_at"],
                                "pdf_url": f"/api/invoice/{i['id']}/pdf", "print_url": f"/api/invoice/{i['id']}/print",
                            }
                            for i in invs
                        ],
                    },
                )

            if path in ("/api/stock", "/api/stock/"):
                search = (qs.get("search", [""])[0]).strip().lower()
                low_only = (qs.get("low_stock_only", [""])[0]).lower() == "true"
                rows = con.execute("SELECT * FROM stock_items WHERE shop_id = ? ORDER BY name ASC", (shop_id,)).fetchall()
                items = [serialize_stock(r) for r in rows]
                if search:
                    items = [i for i in items if search in i["name"].lower() or search in i["sku"].lower() or search in i["hsn_code"].lower()]
                if low_only:
                    items = [i for i in items if i["is_low_stock"]]
                return self._send_json(200, items)

            if path == "/api/stock/movements":
                limit = int(qs.get("limit", ["50"])[0])
                rows = con.execute("SELECT * FROM stock_movements WHERE shop_id = ? ORDER BY created_at DESC, id DESC LIMIT ?", (shop_id, limit)).fetchall()
                pmap = {r["id"]: dict(r) for r in con.execute("SELECT * FROM stock_items WHERE shop_id = ?", (shop_id,)).fetchall()}
                return self._send_json(
                    200,
                    [
                        {
                            "id": m["id"], "product_id": m["product_id"],
                            "product_name": pmap.get(m["product_id"], {}).get("name", "Unknown"),
                            "sku": pmap.get(m["product_id"], {}).get("sku", ""),
                            "base_unit": pmap.get(m["product_id"], {}).get("base_unit", "kg"),
                            "change_qty": m["change_qty"], "reason": m["reason"],
                            "reference_invoice_id": m["reference_invoice_id"], "created_at": m["created_at"],
                        }
                        for m in rows
                    ],
                )

            if path in ("/api/invoice", "/api/invoice/"):
                itype = (qs.get("invoice_type", [""])[0]).strip().upper()
                status = (qs.get("status", [""])[0]).strip().upper()
                search = (qs.get("search", [""])[0]).strip().lower()
                sql = "SELECT * FROM invoices WHERE shop_id = ?"
                params = [shop_id]
                if itype:
                    sql += " AND invoice_type = ?"
                    params.append(itype)
                if status:
                    sql += " AND status = ?"
                    params.append(status)
                sql += " ORDER BY created_at DESC, id DESC"
                rows = con.execute(sql, params).fetchall()
                pmap = {r["id"]: dict(r) for r in con.execute("SELECT * FROM parties WHERE shop_id = ?", (shop_id,)).fetchall()}
                out = [serialize_invoice(con, r, pmap.get(r["party_id"], {"name": "Unknown"}), shop) for r in rows]
                if search:
                    out = [r for r in out if search in r["invoice_number"].lower() or search in r["party_name"].lower()]
                return self._send_json(200, out)

            m_inv = re.fullmatch(r"/api/invoice/(\d+)", path)
            if m_inv:
                inv_row = con.execute("SELECT * FROM invoices WHERE id = ? AND shop_id = ?", (int(m_inv.group(1)), shop_id)).fetchone()
                if not inv_row:
                    return self._send_json(404, {"detail": "Invoice not found"})
                party = dict(con.execute("SELECT * FROM parties WHERE id = ?", (inv_row["party_id"],)).fetchone())
                data = serialize_invoice(con, inv_row, party, shop)
                data["party_phone"] = party["phone"]
                data["party_gstin"] = party.get("gstin")
                data["party_state_code"] = party["state_code"]
                data["party_address"] = party.get("address")
                data["shop"] = shop
                return self._send_json(200, data)

            if path in ("/api/ledger", "/api/ledger/"):
                pid_str = qs.get("party_id", [""])[0]
                if pid_str:
                    rows = con.execute("SELECT * FROM ledger_entries WHERE shop_id = ? AND party_id = ? ORDER BY created_at DESC, id DESC LIMIT 100", (shop_id, int(pid_str))).fetchall()
                else:
                    rows = con.execute("SELECT * FROM ledger_entries WHERE shop_id = ? ORDER BY created_at DESC, id DESC LIMIT 100", (shop_id,)).fetchall()
                pmap = {r["id"]: dict(r) for r in con.execute("SELECT * FROM parties WHERE shop_id = ?", (shop_id,)).fetchall()}
                return self._send_json(
                    200,
                    [
                        {
                            "id": e["id"], "party_id": e["party_id"],
                            "party_name": pmap.get(e["party_id"], {}).get("name", "Unknown"),
                            "party_type": pmap.get(e["party_id"], {}).get("party_type", ""),
                            "invoice_id": e["invoice_id"], "entry_type": e["entry_type"],
                            "amount": e["amount"], "payment_mode": e["payment_mode"],
                            "notes": e["notes"], "created_at": e["created_at"],
                        }
                        for e in rows
                    ],
                )

            if path == "/api/ledger/export/csv":
                rows = con.execute("SELECT * FROM ledger_entries WHERE shop_id = ? ORDER BY id DESC", (shop_id,)).fetchall()
                pmap = {r["id"]: dict(r) for r in con.execute("SELECT * FROM parties WHERE shop_id = ?", (shop_id,)).fetchall()}
                out = io.StringIO()
                w = csv.writer(out)
                w.writerow(["Date", "Party Name", "Party Type", "Entry Type", "Amount", "Payment Mode", "Notes"])
                for e in rows:
                    p = pmap.get(e["party_id"], {})
                    w.writerow([e["created_at"][:16], p.get("name", ""), p.get("party_type", ""), e["entry_type"], f"{e['amount']:.2f}", e["payment_mode"], e["notes"] or ""])
                return self._send_bytes(200, out.getvalue().encode("utf-8"), "text/csv", {"Content-Disposition": 'attachment; filename="vyaparflow_khata_ledger.csv"'})

            if path == "/api/ledger/ageing":
                return self._send_json(200, compute_credit_ageing(con, shop_id, shop))

            if path in ("/api/settings", "/api/settings/"):
                return self._send_json(
                    200,
                    {
                        "id": shop["id"], "shop_name": shop["shop_name"], "gstin": shop["gstin"],
                        "state_code": get_state_code(shop["gstin"], "37"), "address": shop["address"],
                        "phone": shop["phone"], "upi_id": shop["upi_id"],
                    },
                )

            return self._send_json(404, {"detail": f"Endpoint {path} not found"})
        except Exception as exc:
            return self._send_json(500, {"detail": str(exc)})
        finally:
            con.close()

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        con = get_conn()
        try:
            if path == "/api/auth/signup":
                payload = self._read_json()
                email = str(payload.get("email", "")).strip().lower()
                password = str(payload.get("password", ""))
                if not email or len(password) < 6:
                    return self._send_json(400, {"detail": "Valid email and password (min 6 chars) required."})
                if con.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone():
                    return self._send_json(400, {"detail": "An account with this email already exists."})
                gstin = str(payload.get("gstin", "")).strip().upper()
                if len(gstin) != 15:
                    return self._send_json(400, {"detail": "Please enter a valid 15-character Shop GSTIN."})
                now_iso = datetime.now(timezone.utc).isoformat()
                scur = con.execute(
                    "INSERT INTO shops(shop_name, gstin, state_code, address, phone, upi_id, created_at) VALUES(?,?,?,?,?,?,?)",
                    (
                        str(payload.get("shop_name", "")).strip(),
                        gstin,
                        get_state_code(gstin, "37"),
                        str(payload.get("address", "")).strip(),
                        str(payload.get("phone", "")).strip(),
                        str(payload.get("upi_id", "")).strip(),
                        now_iso,
                    ),
                )
                shop_id = scur.lastrowid
                ucur = con.execute(
                    "INSERT INTO users(shop_id, full_name, email, phone, password_hash, role, is_active, created_at) VALUES(?,?,?,?,?,?,1,?)",
                    (
                        shop_id,
                        str(payload.get("full_name", "")).strip(),
                        email,
                        str(payload.get("phone", "")).strip(),
                        hash_password(password),
                        "OWNER",
                        now_iso,
                    ),
                )
                user_id = ucur.lastrowid
                con.commit()
                shop = dict(con.execute("SELECT * FROM shops WHERE id = ?", (shop_id,)).fetchone())
                user = dict(con.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())
                return self._send_json(
                    201,
                    {
                        "access_token": create_access_token(user_id, shop_id, user["role"]),
                        "token_type": "bearer",
                        "user": {k: user[k] for k in ("id", "full_name", "email", "phone", "role", "shop_id")},
                        "shop": shop,
                    },
                )

            if path == "/api/auth/login":
                payload = self._read_json()
                email = str(payload.get("email", "")).strip().lower()
                password = str(payload.get("password", ""))
                urow = con.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
                if not urow or not verify_password(password, urow["password_hash"]):
                    return self._send_json(401, {"detail": "Invalid email or password."})
                user = dict(urow)
                shop = dict(con.execute("SELECT * FROM shops WHERE id = ?", (user["shop_id"],)).fetchone())
                return self._send_json(
                    200,
                    {
                        "access_token": create_access_token(user["id"], shop["id"], user["role"]),
                        "token_type": "bearer",
                        "user": {k: user[k] for k in ("id", "full_name", "email", "phone", "role", "shop_id")},
                        "shop": shop,
                    },
                )

            user = self._auth_user(con)
            if not user:
                return self._send_json(401, {"detail": "Authentication required. Please log in."})
            shop_id = user["shop_id"]
            shop = dict(con.execute("SELECT * FROM shops WHERE id = ?", (shop_id,)).fetchone())

            if path == "/api/auth/team":
                if user["role"] != "OWNER":
                    return self._send_json(403, {"detail": "Only the Shop Owner can add team members."})
                payload = self._read_json()
                email = str(payload.get("email", "")).strip().lower()
                password = str(payload.get("password", ""))
                if not email or len(password) < 6:
                    return self._send_json(400, {"detail": "Valid email and password (min 6 chars) required."})
                if con.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone():
                    return self._send_json(400, {"detail": "Email already registered."})
                role = str(payload.get("role", "STAFF")).strip().upper()
                if role not in ("MANAGER", "STAFF"):
                    role = "STAFF"
                cur = con.execute(
                    "INSERT INTO users(shop_id, full_name, email, phone, password_hash, role, is_active, created_at) VALUES(?,?,?,?,?,?,1,?)",
                    (shop_id, str(payload["full_name"]).strip(), email, (payload.get("phone") or "").strip(), hash_password(password), role, datetime.now(timezone.utc).isoformat()),
                )
                con.commit()
                return self._send_json(201, {"id": cur.lastrowid, "full_name": payload["full_name"], "email": email, "role": role})

            if path in ("/api/parties", "/api/parties/"):
                payload = self._read_json()
                ptype = str(payload.get("party_type", "CUSTOMER")).strip().upper()
                gstin = (payload.get("gstin") or "").strip().upper() or None
                upi_id = (payload.get("upi_id") or "").strip() or None
                if ptype == "AGENCY" and not upi_id:
                    return self._send_json(400, {"detail": "Agency UPI ID is required when adding an agency."})
                state_code = get_state_code(gstin, str(payload.get("state_code", "37")))
                cur = con.execute(
                    "INSERT INTO parties(shop_id, name, party_type, phone, upi_id, gstin, state_code, address, opening_balance, credit_limit, credit_days, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        shop_id,
                        str(payload["name"]).strip(),
                        ptype,
                        str(payload["phone"]).strip(),
                        upi_id,
                        gstin,
                        state_code,
                        (payload.get("address") or "").strip() or None,
                        float(payload.get("opening_balance", 0.0)),
                        float(payload.get("credit_limit", 100000.0)),
                        int(payload.get("credit_days", 30)),
                        datetime.now(timezone.utc).isoformat(),
                    ),
                )
                con.commit()
                prow = con.execute("SELECT * FROM parties WHERE id = ?", (cur.lastrowid,)).fetchone()
                return self._send_json(201, serialize_party(con, prow, shop))

            if path in ("/api/stock", "/api/stock/"):
                payload = self._read_json()
                sku = str(payload["sku"]).strip().upper()
                if con.execute("SELECT id FROM stock_items WHERE shop_id = ? AND sku = ?", (shop_id, sku)).fetchone():
                    return self._send_json(400, {"detail": "SKU already exists in your shop"})
                opening = round(float(payload.get("stock_in_base_units", 0.0)), 3)
                cur = con.execute(
                    "INSERT INTO stock_items(shop_id, sku, name, hsn_code, gst_rate, base_unit, pack_unit, units_per_pack, stock_in_base_units, reorder_level, purchase_price, wholesale_price) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        shop_id, sku, str(payload["name"]).strip(), str(payload.get("hsn_code", "1512")),
                        float(payload.get("gst_rate", 5.0)), str(payload.get("base_unit", "kg")).strip(),
                        str(payload.get("pack_unit", "bag")).strip(), max(float(payload.get("units_per_pack", 1.0)), 0.001),
                        opening, float(payload.get("reorder_level", 10.0)),
                        float(payload.get("purchase_price", 0.0)), float(payload.get("wholesale_price", 0.0)),
                    ),
                )
                pid = cur.lastrowid
                if opening > 0:
                    con.execute(
                        "INSERT INTO stock_movements(shop_id, product_id, change_qty, reason, created_at) VALUES(?,?,?,?,?)",
                        (shop_id, pid, opening, "OPENING_STOCK", datetime.now(timezone.utc).isoformat()),
                    )
                con.commit()
                srow = con.execute("SELECT * FROM stock_items WHERE id = ?", (pid,)).fetchone()
                return self._send_json(201, serialize_stock(srow))

            m_adj = re.fullmatch(r"/api/stock/(\d+)/adjust", path)
            if m_adj:
                pid = int(m_adj.group(1))
                payload = self._read_json()
                srow = con.execute("SELECT * FROM stock_items WHERE id = ? AND shop_id = ?", (pid, shop_id)).fetchone()
                if not srow:
                    return self._send_json(404, {"detail": "Product not found"})
                delta = round(float(payload.get("change_packs", 0)) * float(srow["units_per_pack"]) + float(payload.get("change_base_units", 0)), 3)
                if float(srow["stock_in_base_units"]) + delta < -1e-6:
                    return self._send_json(400, {"detail": "Stock cannot go below zero"})
                con.execute("UPDATE stock_items SET stock_in_base_units = ROUND(stock_in_base_units + ?, 3) WHERE id = ?", (delta, pid))
                con.execute(
                    "INSERT INTO stock_movements(shop_id, product_id, change_qty, reason, created_at) VALUES(?,?,?,?,?)",
                    (shop_id, pid, delta, str(payload.get("reason", "MANUAL_ADJUST")), datetime.now(timezone.utc).isoformat()),
                )
                con.commit()
                return self._send_json(200, serialize_stock(con.execute("SELECT * FROM stock_items WHERE id = ?", (pid,)).fetchone()))

            if path in ("/api/invoice", "/api/invoice/"):
                payload = self._read_json()
                try:
                    created = create_invoice_record(con, shop_id, user["id"], payload)
                    con.commit()
                    return self._send_json(201, created)
                except ValueError as ve:
                    con.rollback()
                    return self._send_json(400, {"detail": str(ve)})

            if path == "/api/ledger/payment":
                payload = self._read_json()
                pid = int(payload["party_id"])
                amt = float(payload["amount"])
                mode = str(payload.get("payment_mode", "UPI")).strip().upper()
                prow = con.execute("SELECT * FROM parties WHERE id = ? AND shop_id = ?", (pid, shop_id)).fetchone()
                if not prow:
                    return self._send_json(404, {"detail": "Party not found"})
                party = dict(prow)
                etype = "CREDIT" if party["party_type"] == "CUSTOMER" else "DEBIT"
                con.execute(
                    "INSERT INTO ledger_entries(shop_id, party_id, entry_type, amount, payment_mode, notes, created_at) VALUES(?,?,?,?,?,?,?)",
                    (shop_id, pid, etype, amt, mode, payload.get("notes") or f"Payment settled via {mode}", datetime.now(timezone.utc).isoformat()),
                )
                rem = amt
                unpaid = con.execute(
                    "SELECT * FROM invoices WHERE party_id = ? AND shop_id = ? AND status != 'PAID' ORDER BY created_at ASC",
                    (pid, shop_id),
                ).fetchall()
                for inv in unpaid:
                    if rem <= 0:
                        break
                    due = round(inv["grand_total"] - inv["amount_paid"], 2)
                    applied = min(rem, due)
                    new_paid = round(inv["amount_paid"] + applied, 2)
                    rem = round(rem - applied, 2)
                    new_status = "PAID" if new_paid >= inv["grand_total"] else "PARTIAL"
                    con.execute("UPDATE invoices SET amount_paid = ?, status = ? WHERE id = ?", (new_paid, new_status, inv["id"]))
                con.commit()
                return self._send_json(201, {"message": "Payment recorded successfully", "party_id": pid, "new_balance": compute_party_balance(con, party)})

            if path == "/api/ledger/manual":
                payload = self._read_json()
                pid = int(payload["party_id"])
                prow = con.execute("SELECT * FROM parties WHERE id = ? AND shop_id = ?", (pid, shop_id)).fetchone()
                if not prow:
                    return self._send_json(404, {"detail": "Party not found"})
                con.execute(
                    "INSERT INTO ledger_entries(shop_id, party_id, entry_type, amount, payment_mode, notes, created_at) VALUES(?,?,?,?,?,?,?)",
                    (shop_id, pid, str(payload["entry_type"]).upper(), float(payload["amount"]), "MANUAL", payload.get("notes") or "Manual Khata entry", datetime.now(timezone.utc).isoformat()),
                )
                con.commit()
                return self._send_json(201, {"message": "Manual entry saved", "new_balance": compute_party_balance(con, dict(prow))})

            if path == "/api/ai/scan-bill":
                ct = self.headers.get("Content-Type", "")
                raw = self._read_body()
                fbytes, fname = parse_multipart_upload(ct, raw)
                return self._send_json(200, scan_bill_payload(fname, fbytes))

            if path == "/api/ai/confirm-scanned-bill":
                payload = self._read_json()
                ag_name = str(payload.get("agency_name", "")).strip()
                ag_upi = (payload.get("agency_upi_id") or "").strip() or None
                ag_gstin = (payload.get("agency_gstin") or "").strip().upper() or None
                if not ag_name:
                    return self._send_json(400, {"detail": "Agency name is required."})
                ag_row = con.execute("SELECT * FROM parties WHERE shop_id = ? AND name = ? AND party_type = 'AGENCY'", (shop_id, ag_name)).fetchone()
                if not ag_row:
                    if not ag_upi:
                        return self._send_json(400, {"detail": "Agency UPI ID is required for new agency."})
                    cur = con.execute(
                        "INSERT INTO parties(shop_id, name, party_type, phone, upi_id, gstin, state_code, created_at) VALUES(?,?,?,?,?,?,?,?)",
                        (shop_id, ag_name, "AGENCY", "910000000000", ag_upi, ag_gstin, get_state_code(ag_gstin, "37"), datetime.now(timezone.utc).isoformat()),
                    )
                    ag_id = cur.lastrowid
                else:
                    ag_id = ag_row["id"]
                    if ag_upi:
                        con.execute("UPDATE parties SET upi_id = ? WHERE id = ?", (ag_upi, ag_id))

                inv_items = []
                for it in payload.get("items", []):
                    sku = str(it.get("sku", "")).strip().upper()
                    name = str(it.get("name", "")).strip()
                    if not sku or not name:
                        return self._send_json(400, {"detail": "Each item must have a valid SKU and Product Name."})
                    prow = con.execute("SELECT * FROM stock_items WHERE shop_id = ? AND sku = ?", (shop_id, sku)).fetchone()
                    if not prow:
                        pcur = con.execute(
                            "INSERT INTO stock_items(shop_id, sku, name, hsn_code, gst_rate, base_unit, pack_unit, units_per_pack, stock_in_base_units, purchase_price, wholesale_price) VALUES(?,?,?,?,?,?,?,?,0,?,?)",
                            (
                                shop_id, sku, name, it.get("hsn_code", "1512"), float(it.get("gst_rate", 5.0)),
                                str(it.get("base_unit", "kg")), str(it.get("pack_unit", "bag")),
                                max(float(it.get("units_per_pack", 1.0)), 0.001), float(it["purchase_price_per_unit"]),
                                round(float(it["purchase_price_per_unit"]) * 1.12, 2),
                            ),
                        )
                        prod_id = pcur.lastrowid
                    else:
                        prod_id = prow["id"]
                    inv_items.append({
                        "product_id": prod_id,
                        "qty": max(float(it["qty_packs"]), 0.01),
                        "unit_type": "pack",
                        "unit_price": float(it["purchase_price_per_unit"]),
                    })

                inv_no = str(payload.get("invoice_number", "")).strip()
                if not inv_no:
                    seq = con.execute("SELECT COUNT(*) FROM invoices WHERE shop_id = ?", (shop_id,)).fetchone()[0] + 1001
                    inv_no = f"PUR-{shop_id}-{seq}"
                elif con.execute("SELECT id FROM invoices WHERE shop_id = ? AND invoice_number = ?", (shop_id, inv_no)).fetchone():
                    cnt = con.execute("SELECT COUNT(*) FROM invoices WHERE shop_id = ?", (shop_id,)).fetchone()[0]
                    inv_no = f"{inv_no}-{cnt + 1}"

                created = create_invoice_record(
                    con,
                    shop_id,
                    user["id"],
                    {
                        "invoice_number": inv_no,
                        "invoice_type": "PURCHASE",
                        "party_id": ag_id,
                        "amount_paid": float(payload.get("amount_paid", 0.0)),
                        "items": inv_items,
                    },
                )
                con.commit()
                return self._send_json(201, created)

            if path == "/api/ai/parse-voice":
                payload = self._read_json()
                lower = str(payload.get("transcript", "")).lower()
                customers = [dict(r) for r in con.execute("SELECT * FROM parties WHERE shop_id = ? AND party_type = 'CUSTOMER'", (shop_id,)).fetchall()]
                products = [dict(r) for r in con.execute("SELECT * FROM stock_items WHERE shop_id = ?", (shop_id,)).fetchall()]
                matched_cust = next((c for c in customers if c["name"].lower() in lower or c["name"].lower().split()[0] in lower), customers[0] if customers else None)
                matched_items = []
                for p in products:
                    tokens = [w for w in p["name"].lower().split() if len(w) > 2]
                    if any(t in lower for t in tokens[:3]):
                        qty = 1.0
                        for t in tokens[:3]:
                            m = re.search(rf"(\d+(?:\.\d+)?)\s*(?:kg|kilo|litre|liter|l|ml|g|gram|carton|cartons|peti|box|boxes|bundle|bundles|sack|sacks|bag|bags|pack|packs|pcs|piece)?\s*(?:\w+\s+){{0,2}}{re.escape(t)}", lower)
                            if m:
                                qty = float(m.group(1))
                                break
                        utype = "base" if any(u in lower for u in ("kg", "kilo", "litre", "liter", "ml", "gram", "pcs", "piece", "loose")) else "pack"
                        matched_items.append({"product_id": p["id"], "product_name": p["name"], "qty": qty, "unit_type": utype, "unit_price": p["wholesale_price"]})
                return self._send_json(
                    200,
                    {
                        "transcript": payload.get("transcript", ""),
                        "party_id": matched_cust["id"] if matched_cust else None,
                        "party_name": matched_cust["name"] if matched_cust else None,
                        "is_credit": any(w in lower for w in ("udhaar", "udhar", "credit", "baaki", "later", "days")),
                        "items": matched_items,
                    },
                )

            if path == "/api/ai/assistant":
                payload = self._read_json()
                q = str(payload.get("question", "")).lower()
                if any(k in q for k in ("low", "stock", "reorder", "inventory")):
                    low = [dict(r) for r in con.execute("SELECT * FROM stock_items WHERE shop_id = ? AND stock_in_base_units <= reorder_level", (shop_id,)).fetchall()]
                    if not low:
                        return self._send_json(200, {"answer": "All SKUs are comfortably above their reorder thresholds."})
                    lines = [f"• {p['name']} ({p['sku']}): {p['stock_in_base_units']:g} {p['base_unit']} left (Reorder at {p['reorder_level']:g})" for p in low]
                    return self._send_json(200, {"answer": f"Found {len(low)} low-stock SKU(s) needing restock:\n" + "\n".join(lines)})
                if any(k in q for k in ("customer", "collect", "receivable", "udhaar", "due")):
                    custs = [dict(r) for r in con.execute("SELECT * FROM parties WHERE shop_id = ? AND party_type = 'CUSTOMER'", (shop_id,)).fetchall()]
                    dues = [(c, compute_party_balance(con, c)) for c in custs]
                    dues = [(c, b) for c, b in dues if b > 0]
                    dues.sort(key=lambda x: x[1], reverse=True)
                    if not dues:
                        return self._send_json(200, {"answer": "Zero pending customer udhaar!"})
                    lines = [f"• {c['name']}: ₹{b:,.2f}" for c, b in dues[:5]]
                    return self._send_json(200, {"answer": f"Total Receivables: ₹{sum(b for _, b in dues):,.2f}:\n" + "\n".join(lines)})
                if any(k in q for k in ("supplier", "agency", "payable", "pay")):
                    ags = [dict(r) for r in con.execute("SELECT * FROM parties WHERE shop_id = ? AND party_type = 'AGENCY'", (shop_id,)).fetchall()]
                    dues = [(a, compute_party_balance(con, a)) for a in ags]
                    dues = [(a, b) for a, b in dues if b > 0]
                    dues.sort(key=lambda x: x[1], reverse=True)
                    if not dues:
                        return self._send_json(200, {"answer": "No pending agency payables right now."})
                    lines = [f"• {a['name']} (UPI: {a.get('upi_id') or 'Not set'}): ₹{b:,.2f}" for a, b in dues[:5]]
                    return self._send_json(200, {"answer": f"Total Agency Payables: ₹{sum(b for _, b in dues):,.2f}:\n" + "\n".join(lines)})
                if any(k in q for k in ("gst", "tax", "eway", "e-way")):
                    sales = [dict(r) for r in con.execute("SELECT * FROM invoices WHERE shop_id = ? AND invoice_type = 'SALE'", (shop_id,)).fetchall()]
                    purs = [dict(r) for r in con.execute("SELECT * FROM invoices WHERE shop_id = ? AND invoice_type = 'PURCHASE'", (shop_id,)).fetchall()]
                    out_g = sum(i["cgst_amount"] + i["sgst_amount"] + i["igst_amount"] for i in sales)
                    in_g = sum(i["cgst_amount"] + i["sgst_amount"] + i["igst_amount"] for i in purs)
                    eway = sum(1 for i in sales if i["eway_bill_required"])
                    return self._send_json(200, {"answer": f"GST Summary:\n• Output GST: ₹{out_g:,.2f}\n• Input Tax Credit: ₹{in_g:,.2f}\n• Net Payable: ₹{max(out_g - in_g, 0.0):,.2f}\n• E-Way Bills (>₹50k): {eway}"})
                prods = [dict(r) for r in con.execute("SELECT * FROM stock_items WHERE shop_id = ?", (shop_id,)).fetchall()]
                val = sum(p["stock_in_base_units"] * p["purchase_price"] for p in prods)
                return self._send_json(200, {"answer": f"Business Pulse: ₹{val:,.2f} inventory across {len(prods)} SKUs. Ask about low stock, customer collections, agency payables, or GST."})

            return self._send_json(404, {"detail": f"Endpoint {path} not found"})
        except Exception as exc:
            return self._send_json(500, {"detail": str(exc)})
        finally:
            con.close()

    def do_PUT(self) -> None:
        path = urlparse(self.path).path
        con = get_conn()
        try:
            user = self._auth_user(con)
            if not user:
                return self._send_json(401, {"detail": "Authentication required."})
            shop_id = user["shop_id"]
            shop = dict(con.execute("SELECT * FROM shops WHERE id = ?", (shop_id,)).fetchone())

            m_party = re.fullmatch(r"/api/parties/(\d+)", path)
            if m_party:
                pid = int(m_party.group(1))
                prow = con.execute("SELECT * FROM parties WHERE id = ? AND shop_id = ?", (pid, shop_id)).fetchone()
                if not prow:
                    return self._send_json(404, {"detail": "Party not found"})
                payload = self._read_json()
                existing = dict(prow)
                name = str(payload.get("name", existing["name"])).strip()
                phone = str(payload.get("phone", existing["phone"])).strip()
                upi_id = (payload.get("upi_id") if "upi_id" in payload else existing.get("upi_id")) or None
                if upi_id:
                    upi_id = upi_id.strip()
                gstin = (payload.get("gstin") if "gstin" in payload else existing.get("gstin")) or None
                if gstin:
                    gstin = gstin.strip().upper()
                address = (payload.get("address") if "address" in payload else existing.get("address")) or None
                credit_limit = float(payload.get("credit_limit", existing["credit_limit"]))
                credit_days = int(payload.get("credit_days", existing["credit_days"]))
                state_code = get_state_code(gstin, existing["state_code"])
                con.execute(
                    "UPDATE parties SET name = ?, phone = ?, upi_id = ?, gstin = ?, state_code = ?, address = ?, credit_limit = ?, credit_days = ? WHERE id = ?",
                    (name, phone, upi_id, gstin, state_code, address, credit_limit, credit_days, pid),
                )
                con.commit()
                updated_row = con.execute("SELECT * FROM parties WHERE id = ?", (pid,)).fetchone()
                return self._send_json(200, serialize_party(con, updated_row, shop))

            if path in ("/api/settings", "/api/settings/"):
                payload = self._read_json()
                gstin = str(payload["gstin"]).strip().upper()
                sc = get_state_code(gstin, "37")
                con.execute(
                    "UPDATE shops SET shop_name = ?, gstin = ?, state_code = ?, address = ?, phone = ?, upi_id = ? WHERE id = ?",
                    (str(payload["shop_name"]).strip(), gstin, sc, str(payload["address"]).strip(), str(payload["phone"]).strip(), str(payload["upi_id"]).strip(), shop_id),
                )
                con.commit()
                updated_shop = dict(con.execute("SELECT * FROM shops WHERE id = ?", (shop_id,)).fetchone())
                return self._send_json(200, {**updated_shop, "state_code": sc})
            return self._send_json(404, {"detail": f"Endpoint {path} not found"})
        except Exception as exc:
            return self._send_json(500, {"detail": str(exc)})
        finally:
            con.close()


if __name__ == "__main__":
    init_db()
    server = ThreadingHTTPServer((HOST, PORT), VyaparFlowHandler)
    print("==================================================================")
    print(f" VyaparFlow OS Pure-Python Server running at http://{HOST}:{PORT}")
    print(f" Database initialized at: {DB_PATH}")
    print("==================================================================")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
        server.server_close()
