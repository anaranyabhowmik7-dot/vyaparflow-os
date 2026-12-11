import React, { useEffect, useState } from "react";
import Link from "next/link";
import DashboardCards from "../components/DashboardCards";
import InvoiceModal from "../components/InvoiceModal";
import BillScannerModal from "../components/BillScannerModal";
import InvoicePreviewModal from "../components/InvoicePreviewModal";
import { API_URL, apiFetch, formatINR } from "../lib/api";

export default function DashboardPage() {
  const [summary, setSummary] = useState(null);
  const [invoices, setInvoices] = useState([]);
  const [invoiceModalOpen, setInvoiceModalOpen] = useState(false);
  const [scannerOpen, setScannerOpen] = useState(false);
  const [previewInvoiceId, setPreviewInvoiceId] = useState(null);
  const [banner, setBanner] = useState(null);

  const loadData = async () => {
    try {
      const [sumData, invData] = await Promise.all([
        apiFetch("/api/dashboard/summary"),
        apiFetch("/api/invoice/"),
      ]);
      setSummary(sumData);
      setInvoices(invData);
    } catch (err) {
      setBanner({ type: "error", text: `Backend not reachable at ${API_URL}. Start FastAPI first.` });
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const handleInvoiceCreated = (created) => {
    if (created.credit_warning) {
      setBanner({ type: "warning", text: `Invoice ${created.invoice_number} created! ${created.credit_warning}` });
    } else {
      setBanner({ type: "success", text: `Invoice ${created.invoice_number} created & stock/ledger updated!` });
    }
    setPreviewInvoiceId(created.id);
    loadData();
  };

  const handleBillCommitted = (created) => {
    setBanner({
      type: "success",
      text: `Agency Bill ${created.invoice_number} scanned! Stock increased & Agency Payable recorded.`,
    });
    loadData();
  };

  const quickRestock = async (item) => {
    await apiFetch(`/api/stock/${item.id}/adjust`, {
      method: "POST",
      body: JSON.stringify({ change_packs: 5, reason: "DASHBOARD_RESTOCK" }),
    });
    setBanner({ type: "success", text: `Restocked +5 ${item.pack_unit}s of ${item.name}.` });
    loadData();
  };

  const buckets = summary?.ageing?.buckets || { "0_30_days": 0, "31_60_days": 0, "60_plus_days": 0 };
  const totalAged = buckets["0_30_days"] + buckets["31_60_days"] + buckets["60_plus_days"] || 1;
  const overdueList = summary?.ageing?.customers || [];

  return (
    <main className="container">
      <div className="page-header">
        <div>
          <h1>Wholesale Command Centre</h1>
          <div className="subtitle">
            {summary?.shop?.shop_name || "ShopFlow OS"} • GSTIN {summary?.shop?.gstin || "37AABCS1429B1Z5"} • UPI {summary?.shop?.upi_id || ""}
          </div>
        </div>
        <div className="btn-group">
          <a className="btn" href={`${API_URL}/api/invoice/export/gstr1`}>
            Export GSTR-1 CSV
          </a>
          <button className="btn btn-dark" onClick={() => setScannerOpen(true)}>
            AI Scan Agency Bill
          </button>
          <button className="btn btn-primary" onClick={() => setInvoiceModalOpen(true)}>
            + New Tax Invoice
          </button>
        </div>
      </div>

      {banner && (
        <div className={`alert alert-${banner.type}`}>
          <span>{banner.text}</span>
          <button className="btn btn-sm" onClick={() => setBanner(null)}>Dismiss</button>
        </div>
      )}

      <DashboardCards summary={summary} />

      <div className="section-grid">
        {/* Credit Ageing & WhatsApp Recovery */}
        <div className="card">
          <div className="card-head">
            <h3>Credit Ageing & Udhaar Recovery</h3>
            <Link href="/khata" className="btn btn-sm">Open Khata &rarr;</Link>
          </div>

          <div className="bar-track" style={{ marginBottom: "0.85rem" }}>
            <div style={{ width: `${(buckets["0_30_days"] / totalAged) * 100}%`, background: "#22c55e" }} />
            <div style={{ width: `${(buckets["31_60_days"] / totalAged) * 100}%`, background: "#f59e0b" }} />
            <div style={{ width: `${(buckets["60_plus_days"] / totalAged) * 100}%`, background: "#ef4444" }} />
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: "0.6rem", marginBottom: "1rem" }}>
            <div style={{ background: "#f0fdf4", padding: "0.65rem", borderRadius: "8px" }}>
              <div style={{ fontSize: "0.74rem", color: "#166534" }}>0–30 Days</div>
              <strong>{formatINR(buckets["0_30_days"])}</strong>
            </div>
            <div style={{ background: "#fffbeb", padding: "0.65rem", borderRadius: "8px" }}>
              <div style={{ fontSize: "0.74rem", color: "#92400e" }}>31–60 Days</div>
              <strong>{formatINR(buckets["31_60_days"])}</strong>
            </div>
            <div style={{ background: "#fef2f2", padding: "0.65rem", borderRadius: "8px" }}>
              <div style={{ fontSize: "0.74rem", color: "#991b1b" }}>60+ Days (Risk)</div>
              <strong>{formatINR(buckets["60_plus_days"])}</strong>
            </div>
          </div>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Customer</th>
                  <th>Due</th>
                  <th>Age</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {overdueList.map((c) => (
                  <tr key={c.party_id}>
                    <td><strong>{c.name}</strong></td>
                    <td><strong>{formatINR(c.balance_due)}</strong></td>
                    <td>
                      <span
                        className={`badge ${
                          c.risk_level === "HIGH"
                            ? "badge-red"
                            : c.risk_level === "MEDIUM"
                            ? "badge-amber"
                            : "badge-green"
                        }`}
                      >
                        {c.oldest_due_days}d
                      </span>
                    </td>
                    <td>
                      <a className="btn btn-whatsapp" href={c.whatsapp_url} target="_blank" rel="noreferrer">
                        WhatsApp UPI
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Low Stock Alerts with One-Click Restock */}
        <div className="card">
          <div className="card-head">
            <h3>Low Stock Reorder Alerts</h3>
            <Link href="/inventory" className="btn btn-sm">All Stock &rarr;</Link>
          </div>
          {(summary?.low_stock_items || []).length === 0 ? (
            <p style={{ color: "#15803d", fontWeight: 600 }}>All wholesale items are above reorder levels.</p>
          ) : (
            <table>
              <thead>
                <tr>
                  <th>Product</th>
                  <th>Available</th>
                  <th>Quick Restock</th>
                </tr>
              </thead>
              <tbody>
                {summary.low_stock_items.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <strong>{item.name}</strong>
                      <div className="sub-text">{item.sku} • Reorder at {item.reorder_level}</div>
                    </td>
                    <td>
                      <span className="badge badge-red">
                        {item.stock_in_base_units} {item.base_unit}
                      </span>
                    </td>
                    <td>
                      <button className="btn btn-sm btn-primary" onClick={() => quickRestock(item)}>
                        +5 {item.pack_unit}s
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>

      {/* Recent Tax Invoices & Purchases */}
      <div className="card">
        <div className="card-head">
          <h3>Recent Tax Invoices & Agency Purchases</h3>
          <Link href="/invoices" className="btn btn-sm">Full Billing Register &rarr;</Link>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Invoice No</th>
                <th>Type</th>
                <th>Party</th>
                <th>GST Split</th>
                <th>Total</th>
                <th>Balance Due</th>
                <th>Status</th>
                <th>Preview / PDF</th>
              </tr>
            </thead>
            <tbody>
              {invoices.slice(0, 8).map((inv) => (
                <tr key={inv.id}>
                  <td>
                    <strong>{inv.invoice_number}</strong>
                    {inv.eway_bill_required && (
                      <div><span className="badge badge-red">E-Way Req</span></div>
                    )}
                  </td>
                  <td>
                    <span className={`badge ${inv.invoice_type === "SALE" ? "badge-blue" : "badge-amber"}`}>
                      {inv.invoice_type}
                    </span>
                  </td>
                  <td>{inv.party_name}</td>
                  <td>
                    {inv.is_interstate
                      ? `IGST ${formatINR(inv.igst_amount)}`
                      : `C+S ${formatINR(inv.cgst_amount + inv.sgst_amount)}`}
                  </td>
                  <td><strong>{formatINR(inv.grand_total)}</strong></td>
                  <td>{formatINR(inv.balance_due)}</td>
                  <td>
                    <span
                      className={`badge ${
                        inv.status === "PAID"
                          ? "badge-green"
                          : inv.status === "PARTIAL"
                          ? "badge-amber"
                          : "badge-red"
                      }`}
                    >
                      {inv.status}
                    </span>
                  </td>
                  <td>
                    <div style={{ display: "flex", gap: "0.4rem" }}>
                      <button className="btn btn-sm" onClick={() => setPreviewInvoiceId(inv.id)}>
                        Preview + QR
                      </button>
                      <a className="btn btn-sm btn-primary" href={`${API_URL}${inv.pdf_url}`} target="_blank" rel="noreferrer">
                        PDF
                      </a>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <InvoiceModal
        isOpen={invoiceModalOpen}
        onClose={() => setInvoiceModalOpen(false)}
        onCreated={handleInvoiceCreated}
      />
      <BillScannerModal
        isOpen={scannerOpen}
        onClose={() => setScannerOpen(false)}
        onCommitted={handleBillCommitted}
      />
      <InvoicePreviewModal
        invoiceId={previewInvoiceId}
        onClose={() => setPreviewInvoiceId(null)}
      />
    </main>
  );
}
