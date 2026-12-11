import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/router";
import { apiFetch, saveAuthSession } from "../lib/api";

export default function SignUpPage() {
  const router = useRouter();
  const [form, setForm] = useState({
    full_name: "",
    email: "",
    phone: "",
    password: "",
    shop_name: "",
    gstin: "",
    address: "",
    upi_id: "",
  });
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLoading(true);
    setError("");
    try {
      const data = await apiFetch("/api/auth/signup", {
        method: "POST",
        body: JSON.stringify(form),
      });
      saveAuthSession(data);
      router.push("/dashboard");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="auth-shell">
      <div className="auth-card" style={{ maxWidth: "560px" }}>
        <div className="auth-brand">
          <span className="brand-icon">VF</span>
          <div>
            <strong>VyaparFlow OS</strong>
            <div className="sub-text">Register Your Wholesale Enterprise</div>
          </div>
        </div>

        <h1 style={{ fontSize: "1.5rem", margin: "1rem 0 0.25rem" }}>Create Business Account</h1>
        <p className="subtitle" style={{ marginBottom: "1.25rem" }}>
          Set up your shop profile, GSTIN, and UPI ID for customer invoices and agency payments.
        </p>

        {error && <div className="alert alert-error">{error}</div>}

        <form onSubmit={handleSubmit} className="form-grid">
          <div className="form-row">
            <div>
              <label>Owner Full Name</label>
              <input placeholder="e.g. Rajesh Kumar" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} required />
            </div>
            <div>
              <label>Mobile Number</label>
              <input placeholder="e.g. 9848012345" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} required />
            </div>
          </div>

          <div className="form-row">
            <div>
              <label>Email Address</label>
              <input type="email" placeholder="owner@business.in" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} required />
            </div>
            <div>
              <label>Password (min 6 chars)</label>
              <input type="password" placeholder="Create strong password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} required />
            </div>
          </div>

          <div className="form-row">
            <div>
              <label>Shop / Enterprise Name</label>
              <input placeholder="e.g. Sri Venkateswara Traders" value={form.shop_name} onChange={(e) => setForm({ ...form, shop_name: e.target.value })} required />
            </div>
            <div>
              <label>Shop GSTIN (15 characters)</label>
              <input maxLength={15} placeholder="e.g. 37AABCS1429B1Z5" value={form.gstin} onChange={(e) => setForm({ ...form, gstin: e.target.value.toUpperCase() })} required />
            </div>
          </div>

          <div className="form-row">
            <div>
              <label>Your Shop UPI ID (for Customer QR)</label>
              <input placeholder="e.g. yourshop@upi" value={form.upi_id} onChange={(e) => setForm({ ...form, upi_id: e.target.value })} required />
            </div>
            <div>
              <label>Market / Godown Address</label>
              <input placeholder="e.g. One Town Market, Vijayawada" value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} required />
            </div>
          </div>

          <button type="submit" className="btn btn-primary" style={{ width: "100%", justifyContent: "center" }} disabled={loading}>
            {loading ? "Creating Workspace..." : "Create Account & Open Dashboard"}
          </button>
        </form>

        <p className="subtitle" style={{ textAlign: "center", marginTop: "1rem" }}>
          Already registered? <Link href="/login" style={{ color: "#2563eb", fontWeight: 700 }}>Log In</Link>
        </p>
      </div>
    </div>
  );
}
