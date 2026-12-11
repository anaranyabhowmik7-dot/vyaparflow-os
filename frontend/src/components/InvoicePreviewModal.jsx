import React, { useEffect, useState } from "react";
import { API_URL, apiFetch, formatDate, formatINR } from "../lib/api";

export default function InvoicePreviewModal({ invoiceId, onClose }) {
  const [inv, setInv] = useState(null);

  useEffect(() => {
    if (!invoiceId) return;
    apiFetch(`/api/invoice/${invoiceId}`).then(setInv).catch(() => setInv(null));
  }, [invoiceId]);

  if (!invoiceId) return null;

  const isPurchase = inv?.invoice_type === "PURCHASE";

  return (
    <div className="modal-backdrop">
      <div className="modal-box" style={{ maxWidth: "760px" }}>
        <div className="card-head">
          <h3 style={{ fontSize: "1.2rem" }}>
            {inv ? `${inv.invoice_number} — ${isPurchase ? "Agency Purchase Bill" : "GST Tax Invoice"}` : "Loading Invoice..."}
          </h3>
          <div className="btn-group">
            {inv && (
              <>
                <a className="btn btn-sm" href={`${API_URL}${inv.print_url}`} target="_blank" rel="noreferrer">
                  Print View
                </a>
                <a className="btn btn-sm btn-primary" href={`${API_URL}${inv.pdf_url}`} target="_blank" rel="noreferrer">
                  Download PDF
                </a>
              </>
            )}
            <button className="btn btn-sm" onClick={onClose}>Close</button>
          </div>
        </div>

        {inv && (
          <div>
            <div
              style={{
                background: "#0f172a",
                color: "#fff",
                borderRadius: "10px",
                padding: "1rem 1.25rem",
                display: "flex",
                justifyContent: "space-between",
                marginBottom: "1rem",
              }}
            >
              <div>
                <strong>{inv.shop?.shop_name}</strong>
                <div style={{ fontSize: "0.8rem", color: "#cbd5e1" }}>{inv.shop?.address}</div>
                <div style={{ fontSize: "0.8rem", color: "#93c5fd" }}>GSTIN: {inv.shop?.gstin}</div>
              </div>
              <div style={{ textAlign: "right", fontSize: "0.85rem" }}>
                <div><strong>{inv.invoice_number}</strong></div>
                <div style={{ color: "#cbd5e1" }}>{formatDate(inv.created_at)}</div>
                <span className={`badge ${inv.status === "PAID" ? "badge-green" : inv.status === "PARTIAL" ? "badge-amber" : "badge-red"}`}>
                  {inv.status}
                </span>
              </div>
            </div>

            <div style={{ display: "flex", justifyContent: "space-between", marginBottom: "1rem" }}>
              <div>
                <div className="sub-text">{isPurchase ? "PURCHASED FROM (AGENCY)" : "BILLED TO (CUSTOMER)"}</div>
                <strong>{inv.party_name}</strong>
                <div className="sub-text">
                  GSTIN: {inv.party_gstin || "Unregistered"} (State {inv.party_state_code}) • {inv.party_phone}
                  {inv.party_upi_id ? ` • UPI: ${inv.party_upi_id}` : ""}
                </div>
              </div>
              <div>
                {inv.eway_bill_required && <span className="badge badge-red">E-WAY BILL REQUIRED (&gt; ₹50,000)</span>}
              </div>
            </div>

            <div className="table-wrap" style={{ marginBottom: "1rem" }}>
              <table>
                <thead>
                  <tr>
                    <th>Item</th>
                    <th>HSN</th>
                    <th>Qty</th>
                    <th>Rate</th>
                    <th>GST</th>
                    <th>Total</th>
                  </tr>
                </thead>
                <tbody>
                  {inv.items.map((it, idx) => (
                    <tr key={idx}>
                      <td><strong>{it.product_name}</strong></td>
                      <td>{it.hsn_code}</td>
                      <td>{it.qty} {it.unit_type} ({it.base_units_total})</td>
                      <td>{formatINR(it.unit_price)}</td>
                      <td>{it.gst_rate}%</td>
                      <td><strong>{formatINR(it.line_total)}</strong></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "1rem", flexWrap: "wrap" }}>
              {inv.payee_upi_id && inv.qr_url ? (
                <div style={{ border: "1px solid #e2e8f0", borderRadius: "10px", padding: "0.8rem", textAlign: "center", background: "#f8fafc" }}>
                  <div style={{ fontSize: "0.78rem", fontWeight: 700, marginBottom: "0.4rem" }}>
                    {isPurchase ? `Scan & Pay Agency (${inv.party_name})` : "Scan & Pay via UPI"}
                  </div>
                  <img
                    src={`${API_URL}${inv.qr_url}`}
                    alt="UPI Payment QR"
                    style={{ width: "136px", height: "136px", display: "block", margin: "0 auto" }}
                  />
                  <div className="sub-text" style={{ marginTop: "0.35rem", fontWeight: 700, color: "#0f172a" }}>
                    {inv.payee_upi_id}
                  </div>
                </div>
              ) : (
                <div style={{ border: "1px dashed #cbd5e1", borderRadius: "10px", padding: "1rem", background: "#f8fafc", maxWidth: "240px" }}>
                  <strong style={{ fontSize: "0.85rem", color: "#b45309" }}>Agency UPI ID Not Added</strong>
                  <div className="sub-text" style={{ marginTop: "0.3rem" }}>
                    Add {inv.party_name}&apos;s UPI ID in <strong>Digital Khata &rarr; Agencies</strong> to scan &amp; pay directly.
                  </div>
                </div>
              )}

              <div style={{ minWidth: "260px", fontSize: "0.9rem" }}>
                <div style={{ display: "flex", justifyContent: "space-between", padding: "0.3rem 0" }}>
                  <span>Taxable Subtotal</span><strong>{formatINR(inv.subtotal)}</strong>
                </div>
                {inv.is_interstate ? (
                  <div style={{ display: "flex", justifyContent: "space-between", padding: "0.3rem 0" }}>
                    <span>IGST (Inter-State)</span><strong>{formatINR(inv.igst_amount)}</strong>
                  </div>
                ) : (
                  <>
                    <div style={{ display: "flex", justifyContent: "space-between", padding: "0.3rem 0" }}>
                      <span>CGST</span><strong>{formatINR(inv.cgst_amount)}</strong>
                    </div>
                    <div style={{ display: "flex", justifyContent: "space-between", padding: "0.3rem 0" }}>
                      <span>SGST</span><strong>{formatINR(inv.sgst_amount)}</strong>
                    </div>
                  </>
                )}
                <div style={{ display: "flex", justifyContent: "space-between", padding: "0.5rem 0", borderTop: "2px solid #0f172a", fontSize: "1.05rem" }}>
                  <strong>Grand Total</strong><strong>{formatINR(inv.grand_total)}</strong>
                </div>
                <div style={{ display: "flex", justifyContent: "space-between", padding: "0.25rem 0" }}>
                  <span>Paid</span><span>{formatINR(inv.amount_paid)}</span>
                </div>
                <div style={{ display: "flex", justifyContent: "space-between", padding: "0.35rem 0", color: inv.balance_due > 0 ? "#b91c1c" : "#15803d", fontWeight: 800 }}>
                  <span>Balance Due</span><span>{formatINR(inv.balance_due)}</span>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
