import json
import re
from app.core.config import settings


def parse_agency_bill_bytes(
    file_bytes: bytes | None,
    filename: str = "agency_bill.jpg",
    preset: str = "itc",
) -> dict:
    """Uses Gemini Vision if GEMINI_API_KEY + google-genai are configured; else reliable offline demo."""
    if settings.GEMINI_API_KEY and file_bytes:
        try:
            from google import genai  # type: ignore
            from google.genai import types  # type: ignore

            client = genai.Client(api_key=settings.GEMINI_API_KEY)
            mime_type = "application/pdf" if filename.lower().endswith(".pdf") else "image/jpeg"
            prompt = (
                "Extract Indian wholesale purchase invoice data as strict JSON with keys: "
                "agency_name (string), agency_gstin (string), invoice_number (string), items (list of objects with "
                "sku, name, hsn_code, gst_rate, qty_packs, units_per_pack, purchase_price_per_unit)."
            )
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=[
                    types.Part.from_bytes(data=file_bytes, mime_type=mime_type),
                    prompt,
                ],
                config=types.GenerateContentConfig(response_mime_type="application/json"),
            )
            parsed = json.loads(response.text)
            parsed["source"] = "gemini_vision"
            return parsed
        except Exception as exc:
            fallback = _demo_bill_payload(filename, preset)
            fallback["note"] = f"Live Gemini call skipped ({exc}); using demo extraction."
            return fallback

    return _demo_bill_payload(filename, preset)


def _demo_bill_payload(filename: str, preset: str = "itc") -> dict:
    if preset == "hul" or "hul" in filename.lower():
        return {
            "source": "demo_ocr_engine",
            "filename": filename,
            "agency_name": "HUL Regional Stockist",
            "agency_gstin": "37AAACH1004N1Z8",
            "invoice_number": "HUL-INV-2026-412",
            "items": [
                {
                    "sku": "DET-SURF-1KG",
                    "name": "Surf Excel Quick Wash 1kg",
                    "hsn_code": "3402",
                    "gst_rate": 18.0,
                    "qty_packs": 6,
                    "units_per_pack": 10,
                    "purchase_price_per_unit": 182.0,
                },
                {
                    "sku": "TEA-RED-500G",
                    "name": "Brooke Bond Red Label Tea 500g",
                    "hsn_code": "0902",
                    "gst_rate": 5.0,
                    "qty_packs": 4,
                    "units_per_pack": 20,
                    "purchase_price_per_unit": 230.0,
                },
            ],
        }

    return {
        "source": "demo_ocr_engine",
        "filename": filename,
        "agency_name": "ITC Wholesale Distributors",
        "agency_gstin": "37AAACI5950L1Z2",
        "invoice_number": "ITC-PUR-2026-884",
        "items": [
            {
                "sku": "OIL-SUN-1L",
                "name": "Freedom Sunflower Oil 1L",
                "hsn_code": "1512",
                "gst_rate": 5.0,
                "qty_packs": 5,
                "units_per_pack": 12,
                "purchase_price_per_unit": 124.0,
            },
            {
                "sku": "ATTA-AASH-5KG",
                "name": "Aashirvaad Shudh Chakki Atta 5kg",
                "hsn_code": "1101",
                "gst_rate": 5.0,
                "qty_packs": 4,
                "units_per_pack": 6,
                "purchase_price_per_unit": 215.0,
            },
        ],
    }


def parse_voice_order_text(transcript: str, products: list, customers: list) -> dict:
    """Parses English / Hinglish / Telugu-English voice billing commands."""
    lower = transcript.lower()

    matched_customer = None
    for cust in customers:
        first_word = cust.name.lower().split()[0]
        if cust.name.lower() in lower or first_word in lower:
            matched_customer = cust
            break

    matched_items = []
    for prod in products:
        tokens = [w for w in prod.name.lower().split() if len(w) > 3]
        if any(tok in lower for tok in tokens[:3]):
            qty = 1
            for tok in tokens[:3]:
                m = re.search(
                    rf"(\d+)\s*(?:carton|cartons|peti|box|boxes|bundle|bundles|sack|sacks|pack|packs|pcs|piece)?\s*(?:\w+\s+){{0,2}}{re.escape(tok)}",
                    lower,
                )
                if m:
                    qty = int(m.group(1))
                    break
            unit_type = "base" if any(u in lower for u in ("pcs", "piece", "loose")) else "pack"
            matched_items.append(
                {
                    "product_id": prod.id,
                    "product_name": prod.name,
                    "qty": qty,
                    "unit_type": unit_type,
                    "unit_price": prod.wholesale_price,
                }
            )

    is_credit = any(w in lower for w in ("udhaar", "udhar", "credit", "baaki", "later", "days"))

    return {
        "transcript": transcript,
        "party_id": matched_customer.id if matched_customer else (customers[0].id if customers else None),
        "party_name": matched_customer.name if matched_customer else None,
        "is_credit": is_credit,
        "items": matched_items,
    }
