import React, { useEffect, useState } from "react";
import { apiFetch } from "../lib/api";

export default function SettingsPage() {
  const [form, setForm] = useState({
    shop_name: "",
    gstin: "",
    address: "",
    phone: "",
    upi_id: "",
  });
  const [team, setTeam] = useState([]);
  const [staffForm, setStaffForm] = useState({ full_name: "", email: "", phone: "", password: "", role: "STAFF" });
  const [msg, setMsg] = useState(null);

  const loadSettings = async () => {
    const [shopData, teamData] = await Promise.all([
      apiFetch("/api/settings/"),
      apiFetch("/api/auth/team").catch(() => []),
    ]);
    setForm(shopData);
    setTeam(teamData);
  };

  useEffect(() => {
    loadSettings();
  }, []);

  const handleSave = async (e) => {
    e.preventDefault();
    try {
      const updated = await apiFetch("/api/settings/", {
        method: "PUT",
        body: JSON.stringify(form),
      });
      setForm(updated);
      setMsg({ type: "success", text: `Saved! Active Seller State Code is now ${updated.state_code}.` });
    } catch (err) {
      setMsg({ type: "error", text: err.message });
    }
  };

  const handleAddStaff = async (e) => {
    e.preventDefault();
    try {
      await apiFetch("/api/auth/team", {
        method: "POST",
        body: JSON.stringify(staffForm),
      });
      setStaffForm({ full_name: "", email: "", phone: "", password: "", role: "STAFF" });
      setMsg({ type: "success", text: "Team member account created!" });
      loadSettings();
    } catch (err) {
      setMsg({ type: "error", text: err.message });
    }
  };

  return (
    <main className="container">
      <div className="page-header">
        <div>
          <h1>Shop Profile, GSTIN & Team Access</h1>
          <div className="subtitle">
            Configure your wholesale business identity, GSTIN state code, shop UPI ID (for customer invoices), and staff logins
          </div>
        </div>
      </div>

      {msg && <div className={`alert alert-${msg.type}`}>{msg.text}</div>}

      <div className="section-grid">
        <form onSubmit={handleSave} className="card form-grid">
          <h3 style={{ margin: 0 }}>Wholesale Business Identity</h3>
          <div>
            <label>Shop / Enterprise Name</label>
            <input value={form.shop_name} onChange={(e) => setForm({ ...form, shop_name: e.target.value })} required />
          </div>
          <div className="form-row">
            <div>
              <label>Shop GSTIN (First 2 digits = State Code)</label>
              <input maxLength={15} value={form.gstin} onChange={(e) => setForm({ ...form, gstin: e.target.value.toUpperCase() })} required />
            </div>
            <div>
              <label>Business Phone</label>
              <input value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} required />
            </div>
          </div>
          <div>
            <label>Your Shop UPI ID (Shown on Customer Sale Invoices &amp; Reminders)</label>
            <input value={form.upi_id} onChange={(e) => setForm({ ...form, upi_id: e.target.value })} required />
          </div>
          <div>
            <label>Godown / Market Address</label>
            <input value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} required />
          </div>
          <div>
            <button type="submit" className="btn btn-primary">Save Shop Settings</button>
          </div>
        </form>

        <div className="card">
          <h3 style={{ marginTop: 0 }}>Staff &amp; Manager Accounts</h3>
          <form onSubmit={handleAddStaff} className="form-grid" style={{ marginBottom: "1rem" }}>
            <div className="form-row">
              <div>
                <label>Staff Name</label>
                <input value={staffForm.full_name} onChange={(e) => setStaffForm({ ...staffForm, full_name: e.target.value })} required />
              </div>
              <div>
                <label>Role</label>
                <select value={staffForm.role} onChange={(e) => setStaffForm({ ...staffForm, role: e.target.value })}>
                  <option value="STAFF">STAFF (Billing &amp; Stock)</option>
                  <option value="MANAGER">MANAGER</option>
                </select>
              </div>
            </div>
            <div className="form-row">
              <div>
                <label>Email</label>
                <input type="email" value={staffForm.email} onChange={(e) => setStaffForm({ ...staffForm, email: e.target.value })} required />
              </div>
              <div>
                <label>Password</label>
                <input type="password" value={staffForm.password} onChange={(e) => setStaffForm({ ...staffForm, password: e.target.value })} required />
              </div>
            </div>
            <div>
              <button type="submit" className="btn btn-dark btn-sm">+ Add Staff Login</button>
            </div>
          </form>

          <table>
            <thead>
              <tr>
                <th>Name</th>
                <th>Email</th>
                <th>Role</th>
              </tr>
            </thead>
            <tbody>
              {team.map((m) => (
                <tr key={m.id}>
                  <td><strong>{m.full_name}</strong></td>
                  <td className="sub-text">{m.email}</td>
                  <td><span className="badge badge-blue">{m.role}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </main>
  );
}
