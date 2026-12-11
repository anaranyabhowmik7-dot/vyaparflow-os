import React, { useEffect, useState } from "react";
import InvoiceModal from "../components/InvoiceModal";
import InvoicePreviewModal from "../components/InvoicePreviewModal";
import { API_URL, apiFetch, formatDate, formatINR } from "../lib/api";

export default function InvoicesPage() {
  const [invoices, setInvoices] = useState([]);
  const [typeFilter, setTypeFilter] = useState("");
  const [search, setSearch] = useState("");
  const [modalOpen, setModalOpen] = useState(false);
  const [modalType, setModalType] = useState("SALE");
  const [previewId, setPreviewId] = useState(null);

  const loadInvoices = async () => {
    const params = new URLSearchParams();
    if (typeFilter) params.set("invoice_type", typeFilter);
    if (search.trim()) params.set("search", search.trim());
    const data = await apiFetch(`/api/invoice/?${params.toString()}`);
    setInvoices(data);
  };

  useEffect(() => {
    loadInvoices();
  }, [typeFilter, search]);

  return (
    <main className="container">
      <div className="page-header">
        <div>
          <h1>GST Tax Invoices & Agency Purchases</h1>
          <div className="subtitle">
            Auto CGST+SGST vs IGST detection, E-Way Bill alerts (&gt; ₹50,000), and scannable UPI QR PDFs
          </div>
        </div>
        <div className="btn-group">
          <a className="btn" href={`${API_URL}/api/invoice/export/gstr1`}>Export GSTR-1 CSV</a>
          <button
            className="btn btn-dark"
            onClick={() => {
              setModalType("PURCHASE");
              setModalOpen(true);
            }}
          >
            + Agency Purchase Bill
          </button>
          <button
            className="btn btn-primary"
            onClick={() => {
              setModalType("SALE");
              setModalOpen(true);
            }}
          >
            + Customer Tax Invoice
          </button>
        </div>
      </div>

      <div className="card">
        <div className="toolbar-row">
          <div className="btn-group">
            <button className={`btn btn-sm ${typeFilter === "" ? "btn-primary" : ""}`} onClick={() => setTypeFilter("")}>All Bills</button>
            <button className={`btn btn-sm ${typeFilter === "SALE" ? "btn-primary" : ""}`} onClick={() => setTypeFilter("SALE")}>Customer Sales</button>
            <button className={`btn btn-sm ${typeFilter === "PURCHASE" ? "btn-primary" : ""}`} onClick={() => setTypeFilter("PURCHASE")}>Agency Purchases</button>
          </div>
          <input
            className="search-input"
            placeholder="Search invoice # or party name..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>

        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Invoice No & Date</th>
                <th>Type</th>
                <th>Party</th>
                <th>Taxable</th>
                <th>GST Split</th>
                <th>Grand Total</th>
                <th>Due</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {invoices.map((inv) => (
                <tr key={inv.id}>
                  <td>
                    <strong>{inv.invoice_number}</strong>
                    <div className="sub-text">{formatDate(inv.created_at)}</div>
                    {inv.eway_bill_required && <span className="badge badge-red">E-Way Req</span>}
                  </td>
                  <td>
                    <span className={`badge ${inv.invoice_type === "SALE" ? "badge-blue" : "badge-amber"}`}>
                      {inv.invoice_type}
                    </span>
                  </td>
                  <td>{inv.party_name}</td>
                  <td>{formatINR(inv.subtotal)}</td>
                  <td>
                    {inv.is_interstate
                      ? `IGST ${formatINR(inv.igst_amount)}`
                      : `CGST+SGST ${formatINR(inv.cgst_amount + inv.sgst_amount)}`}
                  </td>
                  <td><strong>{formatINR(inv.grand_total)}</strong></td>
                  <td>{formatINR(inv.balance_due)}</td>
                  <td>
                    <span className={`badge ${inv.status === "PAID" ? "badge-green" : inv.status === "PARTIAL" ? "badge-amber" : "badge-red"}`}>
                      {inv.status}
                    </span>
                  </td>
                  <td>
                    <div style={{ display: "flex", gap: "0.4rem" }}>
                      <button className="btn btn-sm" onClick={() => setPreviewId(inv.id)}>View + QR</button>
                      <a className="btn btn-sm btn-primary" href={`${API_URL}${inv.pdf_url}`} target="_blank" rel="noreferrer">PDF</a>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <InvoiceModal
        isOpen={modalOpen}
        defaultType={modalType}
        onClose={() => setModalOpen(false)}
        onCreated={(created) => {
          setPreviewId(created.id);
          loadInvoices();
        }}
      />
      <InvoicePreviewModal invoiceId={previewId} onClose={() => setPreviewId(null)} />
    </main>
  );
}
