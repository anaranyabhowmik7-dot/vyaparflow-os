import React, { useEffect, useState } from "react";
import { apiFetch, formatINR } from "../lib/api";

export default function InvoiceModal({ isOpen, onClose, onCreated, defaultType = "SALE" }) {
  const [invoiceType, setInvoiceType] = useState(defaultType);
  const [parties, setParties] = useState([]);
  const [products, setProducts] = useState([]);
  const [shopState, setShopState] = useState("37");
  const [partyId, setPartyId] = useState("");
  const [amountPaid, setAmountPaid] = useState("0");
  const [paymentMode, setPaymentMode] = useState("UPI");
  const [lines, setLines] = useState([{ product_id: "", qty: 1, unit_type: "base", unit_price: "" }]);
  const [voiceText, setVoiceText] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!isOpen) return;
    setInvoiceType(defaultType);
  }, [isOpen, defaultType]);

  useEffect(() => {
    if (!isOpen) return;
    const targetPartyType = invoiceType === "SALE" ? "CUSTOMER" : "AGENCY";
    Promise.all([
      apiFetch(`/api/parties/?party_type=${targetPartyType}`),
      apiFetch("/api/stock/"),
      apiFetch("/api/settings/"),
    ]).then(([partyData, prodData, shopData]) => {
      setParties(partyData);
      setProducts(prodData);
      setShopState(shopData.state_code || "37");
      setPartyId(partyData[0] ? String(partyData[0].id) : "");
      if (prodData.length > 0 && (!lines[0] || !lines[0].product_id)) {
        setLines([{ product_id: String(prodData[0].id), qty: 1, unit_type: "base", unit_price: "" }]);
      }
    });
  }, [isOpen, invoiceType]);

  if (!isOpen) return null;

  const updateLine = (idx, field, value) => {
    setLines((prev) => prev.map((l, i) => (i === idx ? { ...l, [field]: value } : l)));
  };

  const addLine = () => {
    const defaultId = products[0] ? String(products[0].id) : "";
    setLines((prev) => [...prev, { product_id: defaultId, qty: 1, unit_type: "base", unit_price: "" }]);
  };

  const removeLine = (idx) => {
    setLines((prev) => prev.filter((_, i) => i !== idx));
  };

  const handleVoiceParse = async () => {
    if (!voiceText.trim()) return;
    setError("");
    try {
      const parsed = await apiFetch("/api/ai/parse-voice", {
        method: "POST",
        body: JSON.stringify({ transcript: voiceText }),
      });
      if (parsed.party_id) setPartyId(String(parsed.party_id));
      if (parsed.items && parsed.items.length > 0) {
        setLines(
          parsed.items.map((it) => ({
            product_id: String(it.product_id),
            qty: it.qty,
            unit_type: it.unit_type,
            unit_price: "",
          }))
        );
      }
      if (parsed.is_credit) setAmountPaid("0");
    } catch (err) {
      setError(err.message);
    }
  };

  const startMic = () => {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      setError("Speech recognition is not supported in this browser. Type your order text directly.");
      return;
    }
    const recognition = new SpeechRecognition();
    recognition.lang = "en-IN";
    recognition.onresult = (event) => {
      setVoiceText(event.results[0][0].transcript);
    };
    recognition.start();
  };

  const selectedParty = parties.find((p) => String(p.id) === String(partyId));
  const isInterstate = selectedParty && selectedParty.state_code !== shopState;

  const preview = lines.reduce(
    (acc, line) => {
      const prod = products.find((p) => String(p.id) === String(line.product_id));
      if (!prod) return acc;
      const baseUnits = line.unit_type === "pack" ? Number(line.qty) * prod.units_per_pack : Number(line.qty);
      const defaultRate = invoiceType === "SALE" ? prod.wholesale_price : prod.purchase_price;
      const rate = line.unit_price !== "" ? Number(line.unit_price) : defaultRate;
      const taxable = baseUnits * rate;
      const tax = taxable * (prod.gst_rate / 100);
      return { taxable: acc.taxable + taxable, tax: acc.tax + tax, total: acc.total + taxable + tax };
    },
    { taxable: 0, tax: 0, total: 0 }
  );

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    if (!partyId) {
      setError(`Please add a ${invoiceType === "SALE" ? "customer" : "agency"} in Digital Khata first.`);
      return;
    }
    if (products.length === 0) {
      setError("Please add products in Inventory first.");
      return;
    }
    setSubmitting(true);
    try {
      const created = await apiFetch("/api/invoice/", {
        method: "POST",
        body: JSON.stringify({
          invoice_type: invoiceType,
          party_id: Number(partyId),
          amount_paid: parseFloat(amountPaid) || 0,
          payment_mode: paymentMode,
          items: lines.map((l) => ({
            product_id: Number(l.product_id),
            qty: Number(l.qty),
            unit_type: l.unit_type,
            unit_price: l.unit_price !== "" ? parseFloat(l.unit_price) : null,
          })),
        }),
      });
      onCreated?.(created);
      onClose?.();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="modal-backdrop">
      <div className="modal-box">
        <div className="card-head">
          <h3 style={{ fontSize: "1.2rem" }}>
            {invoiceType === "SALE" ? "Create GST Tax Invoice (Sale)" : "Record Agency Purchase Bill"}
          </h3>
          <button className="btn btn-sm" onClick={onClose}>Close</button>
        </div>

        <div className="btn-group" style={{ marginBottom: "1rem" }}>
          <button
            type="button"
            className={`btn btn-sm ${invoiceType === "SALE" ? "btn-primary" : ""}`}
            onClick={() => setInvoiceType("SALE")}
          >
            Customer Sale (Stock Out)
          </button>
          <button
            type="button"
            className={`btn btn-sm ${invoiceType === "PURCHASE" ? "btn-primary" : ""}`}
            onClick={() => setInvoiceType("PURCHASE")}
          >
            Agency Purchase (Stock In)
          </button>
        </div>

        {invoiceType === "SALE" && (
          <div className="card" style={{ background: "#f8fafc", marginBottom: "1rem", padding: "0.85rem" }}>
            <label>AI Voice-to-Bill (English / Hinglish)</label>
            <div style={{ display: "flex", gap: "0.5rem" }}>
              <input
                type="text"
                placeholder='e.g. "2.5 kg toor dal and 5 litre oil udhaar"'
                value={voiceText}
                onChange={(e) => setVoiceText(e.target.value)}
              />
              <button type="button" className="btn btn-sm" onClick={startMic}>Mic</button>
              <button type="button" className="btn btn-dark btn-sm" onClick={handleVoiceParse}>Auto-Fill</button>
            </div>
          </div>
        )}

        {error && <div className="alert alert-error">{error}</div>}

        <form onSubmit={handleSubmit} className="form-grid">
          <div>
            <label>
              {invoiceType === "SALE" ? "Customer" : "Agency"} (GSTIN State auto-detects CGST+SGST vs IGST)
            </label>
            <select value={partyId} onChange={(e) => setPartyId(e.target.value)} required>
              {parties.length === 0 ? (
                <option value="">No {invoiceType === "SALE" ? "customers" : "agencies"} added yet</option>
              ) : (
                parties.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} — State {p.state_code} (Balance: {formatINR(p.net_balance)})
                  </option>
                ))
              )}
            </select>
          </div>

          <div>
            <label>Line Items (Supports kg, litre, pcs, or bulk packs)</label>
            {lines.map((line, idx) => {
              const prod = products.find((p) => String(p.id) === String(line.product_id));
              const baseU = prod?.base_unit || "kg";
              const packU = prod?.pack_unit || "bag";
              const upp = prod?.units_per_pack || 1;
              return (
                <div
                  key={idx}
                  style={{
                    display: "grid",
                    gridTemplateColumns: "2fr 0.65fr 1.15fr 0.85fr auto",
                    gap: "0.45rem",
                    marginBottom: "0.45rem",
                  }}
                >
                  <select value={line.product_id} onChange={(e) => updateLine(idx, "product_id", e.target.value)}>
                    {products.length === 0 ? (
                      <option value="">No products in inventory</option>
                    ) : (
                      products.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name} ({p.stock_in_base_units} {p.base_unit})
                        </option>
                      ))
                    )}
                  </select>
                  <input
                    type="number"
                    step="0.01"
                    min="0.01"
                    value={line.qty}
                    onChange={(e) => updateLine(idx, "qty", e.target.value)}
                  />
                  <select value={line.unit_type} onChange={(e) => updateLine(idx, "unit_type", e.target.value)}>
                    <option value="base">{baseU}</option>
                    {upp > 1 && (
                      <option value="pack">
                        {packU} ({upp} {baseU})
                      </option>
                    )}
                  </select>
                  <input
                    type="number"
                    step="0.01"
                    placeholder={`₹/${baseU}`}
                    value={line.unit_price}
                    onChange={(e) => updateLine(idx, "unit_price", e.target.value)}
                  />
                  {lines.length > 1 && (
                    <button type="button" className="btn btn-sm" onClick={() => removeLine(idx)}>X</button>
                  )}
                </div>
              );
            })}
            <button type="button" className="btn btn-sm" onClick={addLine}>+ Add Item</button>
          </div>

          <div className="form-row">
            <div>
              <label>Amount Paid Now (₹) — 0 for Full Credit</label>
              <input
                type="number"
                step="0.01"
                min="0"
                value={amountPaid}
                onChange={(e) => setAmountPaid(e.target.value)}
              />
            </div>
            <div>
              <label>Payment Mode</label>
              <select value={paymentMode} onChange={(e) => setPaymentMode(e.target.value)}>
                <option value="UPI">UPI</option>
                <option value="CASH">Cash</option>
                <option value="BANK">Bank Transfer / NEFT</option>
              </select>
            </div>
          </div>

          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              paddingTop: "0.75rem",
              borderTop: "1px solid #e2e8f0",
              flexWrap: "wrap",
              gap: "0.75rem",
            }}
          >
            <div>
              <strong>Grand Total: {formatINR(preview.total)}</strong>
              <div className="sub-text">
                {isInterstate ? `Inter-State IGST: ${formatINR(preview.tax)}` : `Intra-State CGST+SGST: ${formatINR(preview.tax)}`}
              </div>
              {preview.total > 50000 && (
                <div style={{ color: "#b91c1c", fontSize: "0.78rem", fontWeight: 700 }}>
                  E-Way Bill Required (&gt; ₹50,000)
                </div>
              )}
            </div>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? "Processing..." : invoiceType === "SALE" ? "Generate Tax Invoice" : "Save Agency Purchase"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
