import Link from "next/link";
import { useRouter } from "next/router";
import { clearAuthSession, getStoredSession } from "../lib/api";

export default function Navbar() {
  const router = useRouter();
  const { user, shop } = getStoredSession();
  const isActive = (path) => (router.pathname === path ? "active" : "");

  const handleLogout = () => {
    clearAuthSession();
    router.push("/login");
  };

  return (
    <header className="navbar">
      <Link href="/dashboard" className="nav-brand">
        <span className="brand-icon">VF</span>
        <span>VyaparFlow OS</span>
        <span className="badge badge-blue">{shop?.shop_name || "Wholesale ERP"}</span>
      </Link>
      <nav className="nav-links">
        <Link href="/dashboard" className={isActive("/dashboard")}>Dashboard</Link>
        <Link href="/invoices" className={isActive("/invoices")}>GST Billing</Link>
        <Link href="/inventory" className={isActive("/inventory")}>Inventory</Link>
        <Link href="/khata" className={isActive("/khata")}>Digital Khata</Link>
        <Link href="/reports" className={isActive("/reports")}>Reports</Link>
        <Link href="/assistant" className={isActive("/assistant")}>AI Copilot</Link>
        <Link href="/settings" className={isActive("/settings")}>Settings</Link>
      </nav>
      <div style={{ display: "flex", alignItems: "center", gap: "0.6rem" }}>
        {user && (
          <span style={{ fontSize: "0.78rem", color: "#cbd5e1" }}>
            {user.full_name} ({user.role})
          </span>
        )}
        <button className="btn btn-sm" onClick={handleLogout}>
          Logout
        </button>
      </div>
    </header>
  );
}
