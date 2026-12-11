import React, { useEffect, useState } from "react";
import { API_URL, apiFetch, formatDate, formatINR } from "../lib/api";

export default function KhataPage() {
  const [tab, setTab] = useState("CUSTOMER");
  const [search, setSearch] = useState("");
  const [parties, setParties] = useState([]);
  const [ledger, setLedger] = useState([]);
  const [payParty, setPayParty] = useState(null);
  const [payAmount, setPayAmount] = useState("");
  const [payMode, setPayMode] = useState("UPI");
  const [payNotes, setPayNotes] = useState("");
  const [editUpiInput, setEditUpiInput] = useState("");
  const [editingUpi, setEditingUpi] = useState(false);
  const [statement, setStatement] = useState(null);
  const [showAddParty, setShowAddParty] = useState(false);
  const [partyError, setPartyError] = useState("");
  const [partyForm, setPartyForm] = useState({
    name: "",
    party_type: "CUSTOMER",
    phone: "",
    upi_id: "",
    gstin: "",
    state_code: "37",
    address: "",
    credit_limit: 100000,
    credit_days: 30,
  });

  const loadAll = async () => {
    const params = new URLSearchParams({ party_type: tab });
    if (search.trim()) params.set("search", search.trim());
    const [pData, lData] = await Promise.all([
      apiFetch(`/api/parties/?${params.toString()}`),
      apiFetch("/api/ledger/"),
    ]);
    setParties(pData);
    setLedger(lData);
  };

  useEffect(() => {
    loadAll();
  }, [tab, search]);

  const openPayModal = (party) => {
    setPayParty(party);
    setPayAmount(String(party.net_balance > 0 ? party.net_balance : ""));
    setPayMode("UPI");
    setPayNotes("");
    setEditUpiInput(party.upi_id || "");
    setEditingUpi(!party.upi_id && party.party_type === "AGENCY");
  };

  const handleSaveAgencyUpi = async () => {
    if (!payParty || !editUpiInput.trim()) return;
    const updated = await apiFetch(`/api/parties/${payParty.id}`, {
      method: "PUT",
      body: JSON.stringify({ upi_id: editUpiInput.trim() }),
    });
    setPayParty(updated);
    setEditingUpi(false);
    loadAll();
  };

  const handleSettlePayment = async (e) => {
    e.preventDefault();
    if (!payParty) return;
    await apiFetch("/api/ledger/payment", {
      method: "POST",
      body: JSON.stringify({
        party_id: payParty.id,
        amount: parseFloat(payAmount),
        payment_mode: payMode,
        notes: payNotes || null,
      }),
    });
    setPayParty(null);
    setPayAmount("");
    setPayNotes("");
    loadAll();
    if (statement && statement.party.id === payParty.id) {
      openStatement(payParty.id);
    }
  };

  const handleCreateParty = async (e) => {
    e.preventDefault();
    setPartyError("");
    try {
      await apiFetch("/api/parties/", {
        method: "POST",
        body: JSON.stringify({
          ...partyForm,
          party_type: tab,
          credit_limit: Number(partyForm.credit_limit),
          credit_days: Number(partyForm.credit_days),
        }),
      });
      setShowAddParty(false);
      setPartyForm({
        name: "",
        party_type: tab,
        phone: "",
        upi_id: "",
        gstin: "",
        state_code: "37",
        address: "",
        credit_limit: 100000,
        credit_days: 30,
      });
      loadAll();
    } catch (err) {
      setPartyError(err.message);
    }
  };

  const openStatement = async (partyId) => {
    const data = await apiFetch(`/api/parties/${partyId}/statement`);
    setStatement(data);
  };

  const agencyQrUrl =
    payParty && payParty.party_type === "AGENCY" && payParty.upi_id
      ? `${API_URL}/api/qr.svg?upi_id=${encodeURIComponent(payParty.upi_id)}&name=${encodeURIComponent(payParty.name)}&amount=${encodeURIComponent(Number(payAmount) > 0 ? Number(payAmount) : Math.max(payParty.net_balance, 0))}&note=${encodeURIComponent(`Payment to ${payParty.name}`)}`
      : null;

  const agencyUpiAppLink =
    payParty && payParty.party_type === "AGENCY" && payParty.upi_id
      ? `upi://pay?pa=${encodeURIComponent(payParty.upi_id)}&pn=${encodeURIComponent(payParty.name)}&am=${(Number(payAmount) > 0 ? Number(payAmount) : Math.max(payParty.net_balance, 0)).toFixed(2)}&cu=INR`
      : null;

  return (
    <main className="container">
      <div className="page-header">
        <div>
          <h1>Digital Khata (Credit & Debit Ledger)</h1>
          <div className="subtitle">
            Track Customer Udhaar (Receivables) & Agency Payables with Agency UPI QR settlement
          </div>
        </div>
        <div className="btn-group">
          <button className={`btn ${tab === "CUSTOMER" ? "btn-primary" : ""}`} onClick={() => setTab("CUSTOMER")}>
            Customers (Receivables)
          </button>
          <button className={`btn ${tab === "AGENCY" ? "btn-primary" : ""}`} onClick={() => setTab("AGENCY")}>
            Agencies (Payables)
          </button>
          <button
            className="btn btn-dark"
            onClick={() => {
              setPartyError("");
              setShowAddParty(true);
            }}
          >
            + Add {tab === "CUSTOMER" ? "Customer" : "Agency"}
          </button>
        </div>
      </div>

      <div className="card" style={{ marginBottom: "1.4rem" }}>
        <div className="toolbar-row">
          <strong>{tab === "CUSTOMER" ? "Wholesale Buyers (Customers)" : "Distributors & Agencies"}</strong>
          <input
            className="search-input"
            placeholder={tab === "AGENCY" ? "Search agency name, phone, UPI ID, GSTIN..." : "Search customer name, phone, GSTIN..."}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>

        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{tab === "CUSTOMER" ? "Customer" : "Agency"}</th>
                {tab === "AGENCY" && <th>Agency UPI ID</th>}
                <th>GSTIN / State</th>
                <th>Credit Limit Usage</th>
                <th>{tab === "CUSTOMER" ? "To Collect" : "To Pay"}</th>
                <th>Oldest Due</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {parties.length === 0 ? (
                <tr>
                  <td colSpan={tab === "AGENCY" ? 7 : 6} style={{ textAlign: "center", color: "#64748b", padding: "1.5rem" }}>
                    No {tab === "CUSTOMER" ? "customers" : "agencies"} added yet. Click <strong>+ Add {tab === "CUSTOMER" ? "Customer" : "Agency"}</strong> above to create one.
                  </td>
                </tr>
              ) : (
                parties.map((p) => (
                  <tr key={p.id}>
                    <td>
                      <strong>{p.name}</strong>
                      <div className="sub-text">{p.phone} • {p.address || "Wholesale Market"}</div>
                    </td>
                    {tab === "AGENCY" && (
                      <td>
                        {p.upi_id ? (
                          <span className="badge badge-blue">{p.upi_id}</span>
                        ) : (
                          <button className="btn btn-sm" onClick={() => openPayModal(p)}>
                            + Set UPI ID
                          </button>
                        )}
                      </td>
                    )}
                    <td>{p.gstin || "Unregistered"} <span className="sub-text">(State {p.state_code})</span></td>
                    <td style={{ minWidth: "150px" }}>
                      <div style={{ fontSize: "0.82rem" }}>{formatINR(p.credit_limit)} ({p.credit_utilization_pct}%)</div>
                      <div className="bar-track" style={{ height: "6px", marginTop: "4px" }}>
                        <div
                          style={{
                            width: `${Math.min(p.credit_utilization_pct, 100)}%`,
                            background: p.credit_utilization_pct > 85 ? "#ef4444" : p.credit_utilization_pct > 50 ? "#f59e0b" : "#22c55e",
                          }}
                        />
                      </div>
                    </td>
                    <td>
                      <strong style={{ color: p.net_balance > 0 ? "#b91c1c" : "#15803d" }}>
                        {formatINR(p.net_balance)}
                      </strong>
                    </td>
                    <td>{p.oldest_due_days > 0 ? `${p.oldest_due_days} days` : "Settled"}</td>
                    <td>
                      <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
                        <button className="btn btn-sm" onClick={() => openStatement(p.id)}>Statement</button>
                        <button
                          className="btn btn-sm btn-primary"
                          onClick={() => openPayModal(p)}
                        >
                          {tab === "CUSTOMER" ? "Receive" : "Pay Agency"}
                        </button>
                        {tab === "CUSTOMER" && p.whatsapp_url && (
                          <a className="btn btn-whatsapp" href={p.whatsapp_url} target="_blank" rel="noreferrer">Remind</a>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card table-wrap">
        <h3 style={{ marginTop: 0 }}>Recent Double-Entry Ledger Transactions</h3>
        <table>
          <thead>
            <tr>
              <th>Date</th>
              <th>Party</th>
              <th>Entry</th>
              <th>Amount</th>
              <th>Mode</th>
              <th>Notes</th>
            </tr>
          </thead>
          <tbody>
            {ledger.length === 0 ? (
              <tr>
                <td colSpan={6} style={{ textAlign: "center", color: "#64748b", padding: "1.2rem" }}>
                  No ledger transactions recorded yet.
                </td>
              </tr>
            ) : (
              ledger.slice(0, 15).map((e) => (
                <tr key={e.id}>
                  <td className="sub-text">{formatDate(e.created_at)}</td>
                  <td>
                    <strong>{e.party_name}</strong> <span className="sub-text">({e.party_type})</span>
                  </td>
                  <td>
                    <span className={`badge ${e.entry_type === "DEBIT" ? "badge-amber" : "badge-green"}`}>
                      {e.entry_type}
                    </span>
                  </td>
                  <td><strong>{formatINR(e.amount)}</strong></td>
                  <td>{e.payment_mode}</td>
                  <td>{e.notes}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {/* Payment Modal — Shows AGENCY UPI ID + Scannable QR Code when paying an Agency */}
      {payParty && (
        <div className="modal-backdrop">
          <div className="modal-box" style={{ maxWidth: payParty.party_type === "AGENCY" ? "540px" : "430px" }}>
            <div className="card-head">
              <h3 style={{ margin: 0 }}>
                {payParty.party_type === "CUSTOMER" ? "Record Payment Received" : `Pay Agency: ${payParty.name}`}
              </h3>
              <button className="btn btn-sm" onClick={() => setPayParty(null)}>Close</button>
            </div>
            <p className="subtitle" style={{ marginBottom: "1rem" }}>
              {payParty.name} • Pending Balance: <strong>{formatINR(payParty.net_balance)}</strong>
            </p>

            {/* Agency UPI QR Scanner Box */}
            {payParty.party_type === "AGENCY" && (
              <div
                style={{
                  border: "1px solid #cbd5e1",
                  borderRadius: "12px",
                  padding: "1rem",
                  marginBottom: "1rem",
                  background: "#f8fafc",
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.5rem" }}>
                  <strong style={{ fontSize: "0.9rem" }}>Scan & Pay Agency via UPI</strong>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => {
                      setEditUpiInput(payParty.upi_id || "");
                      setEditingUpi(!editingUpi);
                    }}
                  >
                    {editingUpi ? "Cancel Edit" : payParty.upi_id ? "Edit Agency UPI" : "+ Add Agency UPI"}
                  </button>
                </div>

                {editingUpi ? (
                  <div style={{ display: "flex", gap: "0.5rem", marginTop: "0.5rem" }}>
                    <input
                      placeholder="Enter Agency UPI ID (e.g. agency@upi)"
                      value={editUpiInput}
                      onChange={(e) => setEditUpiInput(e.target.value)}
                    />
                    <button type="button" className="btn btn-primary btn-sm" onClick={handleSaveAgencyUpi}>
                      Save UPI
                    </button>
                  </div>
                ) : agencyQrUrl ? (
                  <div style={{ display: "flex", alignItems: "center", gap: "1rem", flexWrap: "wrap" }}>
                    <img
                      src={agencyQrUrl}
                      alt="Agency UPI QR Code"
                      style={{
                        width: "148px",
                        height: "148px",
                        background: "#fff",
                        padding: "6px",
                        borderRadius: "8px",
                        border: "1px solid #e2e8f0",
                      }}
                    />
                    <div style={{ flex: 1, minWidth: "180px" }}>
                      <div className="sub-text">Payee Agency</div>
                      <strong>{payParty.name}</strong>
                      <div className="sub-text" style={{ marginTop: "0.35rem" }}>Agency UPI ID</div>
                      <div style={{ fontWeight: 700, color: "#1d4ed8", wordBreak: "break-all" }}>{payParty.upi_id}</div>
                      <div style={{ fontSize: "0.85rem", marginTop: "0.4rem" }}>
                        Amount: <strong>{formatINR(Number(payAmount) > 0 ? Number(payAmount) : Math.max(payParty.net_balance, 0))}</strong>
                      </div>
                      {agencyUpiAppLink && (
                        <a
                          href={agencyUpiAppLink}
                          className="btn btn-sm btn-dark"
                          style={{ marginTop: "0.55rem" }}
                        >
                          Open UPI App
                        </a>
                      )}
                    </div>
                  </div>
                ) : (
                  <div style={{ color: "#b45309", fontSize: "0.85rem" }}>
                    No UPI ID saved for this agency yet. Click <strong>+ Add Agency UPI</strong> above to generate the payment QR scanner.
                  </div>
                )}
              </div>
            )}

            <form onSubmit={handleSettlePayment} className="form-grid">
              <div className="form-row">
                <div>
                  <label>Amount Paid (₹)</label>
                  <input type="number" step="0.01" min="1" value={payAmount} onChange={(e) => setPayAmount(e.target.value)} required />
                </div>
                <div>
                  <label>Payment Mode</label>
                  <select value={payMode} onChange={(e) => setPayMode(e.target.value)}>
                    <option value="UPI">UPI</option>
                    <option value="CASH">Cash</option>
                    <option value="BANK">Bank Transfer / NEFT</option>
                  </select>
                </div>
              </div>
              <div>
                <label>Reference / UTR Note (Optional)</label>
                <input placeholder="e.g. UPI Ref / UTR number..." value={payNotes} onChange={(e) => setPayNotes(e.target.value)} />
              </div>
              <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.5rem" }}>
                <button type="button" className="btn" onClick={() => setPayParty(null)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Confirm Settlement</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Add Customer / Agency Modal — Asks for Agency UPI ID! */}
      {showAddParty && (
        <div className="modal-backdrop">
          <div className="modal-box">
            <div className="card-head">
              <h3>Add New {tab === "CUSTOMER" ? "Wholesale Customer" : "Agency / Distributor"}</h3>
              <button className="btn btn-sm" onClick={() => setShowAddParty(false)}>Close</button>
            </div>
            {partyError && <div className="alert alert-error">{partyError}</div>}
            <form onSubmit={handleCreateParty} className="form-grid">
              <div className="form-row">
                <div>
                  <label>{tab === "CUSTOMER" ? "Customer Business Name" : "Agency / Distributor Name"}</label>
                  <input
                    placeholder={tab === "CUSTOMER" ? "e.g. Sri Lakshmi Kirana" : "e.g. ITC Wholesale Distributors"}
                    value={partyForm.name}
                    onChange={(e) => setPartyForm({ ...partyForm, name: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <label>WhatsApp / Contact Phone</label>
                  <input
                    placeholder="e.g. 919848012345"
                    value={partyForm.phone}
                    onChange={(e) => setPartyForm({ ...partyForm, phone: e.target.value })}
                    required
                  />
                </div>
              </div>

              <div className="form-row">
                <div>
                  <label>
                    {tab === "AGENCY" ? "Agency UPI ID (Required for QR Payments)" : "Customer UPI ID (Optional)"}
                  </label>
                  <input
                    placeholder={tab === "AGENCY" ? "e.g. agency.distributor@upi" : "e.g. customer@upi"}
                    value={partyForm.upi_id}
                    onChange={(e) => setPartyForm({ ...partyForm, upi_id: e.target.value })}
                    required={tab === "AGENCY"}
                  />
                </div>
                <div>
                  <label>GSTIN (Auto-detects state)</label>
                  <input
                    maxLength={15}
                    placeholder="e.g. 37AABCS1234K1Z5"
                    value={partyForm.gstin}
                    onChange={(e) => setPartyForm({ ...partyForm, gstin: e.target.value.toUpperCase() })}
                  />
                </div>
              </div>

              <div className="form-row">
                <div>
                  <label>State Code (if no GSTIN)</label>
                  <input value={partyForm.state_code} onChange={(e) => setPartyForm({ ...partyForm, state_code: e.target.value })} />
                </div>
                <div>
                  <label>Credit Limit (₹)</label>
                  <input type="number" value={partyForm.credit_limit} onChange={(e) => setPartyForm({ ...partyForm, credit_limit: e.target.value })} />
                </div>
              </div>

              <div className="form-row">
                <div>
                  <label>Credit Period (Days)</label>
                  <input type="number" value={partyForm.credit_days} onChange={(e) => setPartyForm({ ...partyForm, credit_days: e.target.value })} />
                </div>
                <div>
                  <label>Market / Godown Address</label>
                  <input placeholder="e.g. Auto Nagar, Vijayawada" value={partyForm.address} onChange={(e) => setPartyForm({ ...partyForm, address: e.target.value })} />
                </div>
              </div>

              <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.5rem" }}>
                <button type="button" className="btn" onClick={() => setShowAddParty(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">
                  Save {tab === "CUSTOMER" ? "Customer" : "Agency"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Party Statement Drill-Down Modal */}
      {statement && (
        <div className="modal-backdrop">
          <div className="modal-box" style={{ maxWidth: "740px" }}>
            <div className="card-head">
              <div>
                <h3 style={{ fontSize: "1.2rem" }}>{statement.party.name} — Khata Statement</h3>
                <div className="sub-text">
                  GSTIN: {statement.party.gstin || "Unregistered"}
                  {statement.party.upi_id ? ` • UPI: ${statement.party.upi_id}` : ""} • Net Balance:{" "}
                  <strong>{formatINR(statement.party.net_balance)}</strong>
                </div>
              </div>
              <button className="btn btn-sm" onClick={() => setStatement(null)}>Close</button>
            </div>

            <div className="table-wrap" style={{ marginBottom: "1rem" }}>
              <table>
                <thead>
                  <tr>
                    <th>Date</th>
                    <th>Entry</th>
                    <th>Mode</th>
                    <th>Notes</th>
                    <th>Amount</th>
                    <th>Running Bal</th>
                  </tr>
                </thead>
                <tbody>
                  {statement.timeline.map((row) => (
                    <tr key={row.id}>
                      <td className="sub-text">{formatDate(row.date)}</td>
                      <td>
                        <span className={`badge ${row.entry_type === "DEBIT" ? "badge-amber" : "badge-green"}`}>
                          {row.entry_type}
                        </span>
                      </td>
                      <td>{row.payment_mode}</td>
                      <td>{row.notes}</td>
                      <td><strong>{formatINR(row.amount)}</strong></td>
                      <td><strong>{formatINR(row.running_balance)}</strong></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {statement.invoices.length > 0 && (
              <div>
                <h4 style={{ margin: "0 0 0.5rem" }}>Linked Invoices</h4>
                <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
                  {statement.invoices.map((inv) => (
                    <a
                      key={inv.id}
                      className="btn btn-sm"
                      href={`${API_URL}${inv.pdf_url}`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      {inv.invoice_number} ({formatINR(inv.grand_total)} • {inv.status})
                    </a>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </main>
  );
}
