import React, { useState } from "react";
import { apiFetch } from "../lib/api";

export default function BillScannerModal({ isOpen, onClose, onCommitted }) {
  const [file, setFile] = useState(null);
  const [agencyName, setAgencyName] = useState("");
  const [agencyUpiId, setAgencyUpiId] = useState("");
  const [agencyGstin, setAgencyGstin] = useState("");
  const [invoiceNumber, setInvoiceNumber] = useState("");
  const [items, setItems] = useState([
    { sku: "", name: "", hsn_code: "1512", gst_rate: 5, base_unit: "kg", pack_unit: "bag", qty_packs: 1, units_per_pack: 25, purchase_price_per_unit: "" },
  ]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  if (!isOpen) return null;

  const handleScan = async () => {
    if (!file) {
      setError("Please select an agency invoice image or PDF first.");
      return;
    }
    setLoading(true);
    setError("");
    try {
      const formData = new FormData();
      formData.append("file", file);
      const data = await apiFetch("/api/ai/scan-bill", {
        method: "POST",
        body: formData,
      });
      if (data.agency_name) setAgencyName(data.agency_name);
      if (data.agency_upi_id) setAgencyUpiId(data.agency_upi_id);
      if (data.agency_gstin) setAgencyGstin(data.agency_gstin);
      if (data.invoice_number) setInvoiceNumber(data.invoice_number);
      if (data.items && data.items.length > 0 && data.items[0].name) {
        setItems(data.items);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const updateItem = (idx, field, val) => {
    setItems((prev) => prev.map((it, i) => (i === idx ? { ...it, [field]: val } : it)));
  };

  const addItemRow = () => {
    setItems((prev) => [
      ...prev,
      { sku: "", name: "", hsn_code: "1512", gst_rate: 5, base_unit: "kg", pack_unit: "bag", qty_packs: 1, units_per_pack: 25, purchase_price_per_unit: "" },
    ]);
  };

  const handleConfirm = async (e) => {
    e.preventDefault();
    setLoading(true);
    setError("");
    try {
      const created = await apiFetch("/api/ai/confirm-scanned-bill", {
        method: "POST",
        body: JSON.stringify({
          agency_name: agencyName,
          agency_upi_id: agencyUpiId,
          agency_gstin: agencyGstin || null,
          invoice_number: invoiceNumber,
          amount_paid: 0,
          items: items.map((it) => ({
            ...it,
            gst_rate: Number(it.gst_rate),
            qty_packs: Number(it.qty_packs),
            units_per_pack: Number(it.units_per_pack) || 1,
            purchase_price_per_unit: Number(it.purchase_price_per_unit),
          })),
        }),
      });
      onCommitted?.(created);
      setFile(null);
      onClose?.();
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="modal-backdrop">
      <div className="modal-box" style={{ maxWidth: "780px" }}>
        <div className="card-head">
          <h3 style={{ fontSize: "1.2rem" }}>Record / Scan Agency Purchase Bill</h3>
          <button className="btn btn-sm" onClick={onClose}>Close</button>
        </div>

        <p className="subtitle" style={{ marginTop: 0, marginBottom: "1rem" }}>
          Upload an agency bill photo/PDF to extract fields with AI OCR, or enter the purchase details below to update Stock and Agency Khata.
        </p>

        {error && <div className="alert alert-error">{error}</div>}

        <div style={{ display: "flex", gap: "0.6rem", marginBottom: "1rem" }}>
          <input type="file" accept="image/*,.pdf" onChange={(e) => setFile(e.target.files?.[0] || null)} />
          <button type="button" className="btn btn-dark" onClick={handleScan} disabled={loading}>
            {loading ? "Extracting..." : "Extract from File"}
          </button>
        </div>

        <form onSubmit={handleConfirm} className="form-grid">
          <div className="form-row">
            <div>
              <label>Agency / Supplier Name</label>
              <input placeholder="e.g. Balaji Agro Distributors" value={agencyName} onChange={(e) => setAgencyName(e.target.value)} required />
            </div>
            <div>
              <label>Agency UPI ID (for QR Payment)</label>
              <input placeholder="e.g. agency@upi" value={agencyUpiId} onChange={(e) => setAgencyUpiId(e.target.value)} required />
            </div>
          </div>

          <div className="form-row">
            <div>
              <label>Agency GSTIN (Optional)</label>
              <input maxLength={15} placeholder="37AABCS1234F1Z2" value={agencyGstin} onChange={(e) => setAgencyGstin(e.target.value.toUpperCase())} />
            </div>
            <div>
              <label>Agency Bill / Invoice Number</label>
              <input placeholder="e.g. INV-2026-101" value={invoiceNumber} onChange={(e) => setInvoiceNumber(e.target.value)} required />
            </div>
          </div>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>SKU</th>
                  <th>Product Name</th>
                  <th>Unit</th>
                  <th>Pack Size</th>
                  <th>Packs</th>
                  <th>Rate / Unit (₹)</th>
                </tr>
              </thead>
              <tbody>
                {items.map((it, i) => (
                  <tr key={i}>
                    <td><input placeholder="SKU" value={it.sku} onChange={(e) => updateItem(i, "sku", e.target.value)} required /></td>
                    <td><input placeholder="Product name" value={it.name} onChange={(e) => updateItem(i, "name", e.target.value)} required /></td>
                    <td>
                      <select value={it.base_unit} onChange={(e) => updateItem(i, "base_unit", e.target.value)}>
                        <option value="kg">kg</option>
                        <option value="litre">litre</option>
                        <option value="pcs">pcs</option>
                        <option value="g">g</option>
                        <option value="ml">ml</option>
                        <option value="packet">packet</option>
                      </select>
                    </td>
                    <td style={{ width: "85px" }}>
                      <input type="number" step="0.01" min="0.01" value={it.units_per_pack} onChange={(e) => updateItem(i, "units_per_pack", e.target.value)} />
                    </td>
                    <td style={{ width: "80px" }}>
                      <input type="number" step="0.01" min="0.01" value={it.qty_packs} onChange={(e) => updateItem(i, "qty_packs", e.target.value)} />
                    </td>
                    <td style={{ width: "105px" }}>
                      <input type="number" step="0.01" min="0" value={it.purchase_price_per_unit} onChange={(e) => updateItem(i, "purchase_price_per_unit", e.target.value)} required />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <button type="button" className="btn btn-sm" onClick={addItemRow}>+ Add Line Item</button>
            <button type="submit" className="btn btn-primary" disabled={loading}>
              {loading ? "Saving..." : "Confirm: Update Stock + Agency Khata"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
