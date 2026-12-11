import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/router";
import { apiFetch, saveAuthSession } from "../lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLoading(true);
    setError("");
    try {
      const data = await apiFetch("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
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
      <div className="auth-card">
        <div className="auth-brand">
          <span className="brand-icon">VF</span>
          <div>
            <strong>VyaparFlow OS</strong>
            <div className="sub-text">Wholesale ERP, GST Billing & Digital Khata</div>
          </div>
        </div>

        <h1 style={{ fontSize: "1.55rem", margin: "1rem 0 0.25rem" }}>Sign in to your account</h1>
        <p className="subtitle" style={{ marginBottom: "1.25rem" }}>
          Enter your registered business credentials to manage inventory, GST invoices, and digital khata.
        </p>

        {error && <div className="alert alert-error">{error}</div>}

        <form onSubmit={handleSubmit} className="form-grid">
          <div>
            <label>Business Email</label>
            <input
              type="email"
              placeholder="owner@yourshop.in"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </div>
          <div>
            <label>Password</label>
            <input
              type="password"
              placeholder="Enter your password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </div>
          <button type="submit" className="btn btn-primary" style={{ width: "100%", justifyContent: "center" }} disabled={loading}>
            {loading ? "Signing in..." : "Log In to Dashboard"}
          </button>
        </form>

        <p className="subtitle" style={{ textAlign: "center", marginTop: "1.25rem" }}>
          New wholesale business? <Link href="/signup" style={{ color: "#2563eb", fontWeight: 700 }}>Create an Account (Sign Up)</Link>
        </p>
      </div>
    </div>
  );
}
