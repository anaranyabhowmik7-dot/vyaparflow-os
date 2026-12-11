import React, { useEffect, useState } from "react";
import { API_URL, apiFetch, formatINR, getToken } from "../lib/api";

export default function ReportsPage() {
  const [monthly, setMonthly] = useState([]);
  const [summary, setSummary] = useState(null);

  useEffect(() => {
    Promise.all([
      apiFetch("/api/dashboard/reports/monthly"),
      apiFetch("/api/dashboard/summary"),
    ]).then(([mData, sData]) => {
      setMonthly(mData);
      setSummary(sData);
    });
  }, []);

  const downloadAuthenticatedCsv = async (endpoint, filename) => {
    const res = await fetch(`${API_URL}${endpoint}`, {
      headers: { Authorization: `Bearer ${getToken()}` },
    });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <main className="container">
      <div className="page-header">
        <div>
          <h1>Business Reports & GST Analytics</h1>
          <div className="subtitle">Monthly sales vs purchases performance, GST Output/Input reconciliation & CSV exports</div>
        </div>
        <div className="btn-group">
          <button className="btn" onClick={() => downloadAuthenticatedCsv("/api/ledger/export/csv", "vyaparflow_ledger.csv")}>
            Export Khata Ledger CSV
          </button>
          <button className="btn btn-primary" onClick={() => downloadAuthenticatedCsv("/api/invoice/export/gstr1", "vyaparflow_gstr1.csv")}>
            Export GSTR-1 Sales CSV
          </button>
        </div>
      </div>

      {summary && (
        <div className="cards-grid">
          <div className="card">
            <div className="card-label">Output GST (Sales)</div>
            <div className="card-value">{formatINR(summary.total_gst_output)}</div>
          </div>
          <div className="card">
            <div className="card-label">Input Tax Credit (Purchases)</div>
            <div className="card-value" style={{ color: "#15803d" }}>{formatINR(summary.total_gst_input)}</div>
          </div>
          <div className="card">
            <div className="card-label">Est. Net GST Payable</div>
            <div className="card-value" style={{ color: "#b45309" }}>{formatINR(summary.net_gst_payable)}</div>
          </div>
          <div className="card">
            <div className="card-label">Stock Valuation (Cost)</div>
            <div className="card-value">{formatINR(summary.inventory_value)}</div>
          </div>
        </div>
      )}

      <div className="card">
        <div className="card-head">
          <h3>Monthly Sales & Purchase Performance</h3>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Month</th>
                <th>Invoices</th>
                <th>Wholesale Sales</th>
                <th>Agency Purchases</th>
                <th>GST Output</th>
                <th>GST Input</th>
                <th>Gross Spread</th>
              </tr>
            </thead>
            <tbody>
              {monthly.map((r) => (
                <tr key={r.month}>
                  <td><strong>{r.month}</strong></td>
                  <td>{r.invoice_count}</td>
                  <td>{formatINR(r.sales)}</td>
                  <td>{formatINR(r.purchases)}</td>
                  <td>{formatINR(r.gst_out)}</td>
                  <td>{formatINR(r.gst_in)}</td>
                  <td style={{ fontWeight: 700, color: r.spread >= 0 ? "#15803d" : "#b91c1c" }}>
                    {formatINR(r.spread)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </main>
  );
}
