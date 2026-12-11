const RAW_API_URL = (process.env.NEXT_PUBLIC_API_URL || "https://vyaparflow-api-uqt9.onrender.com").trim();
export const API_URL = RAW_API_URL.split("]")[0].replace(/\/+$/, "");

export function getToken() {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("vf_token");
}

export function saveAuthSession(authData) {
  if (typeof window === "undefined") return;
  localStorage.setItem("vf_token", authData.access_token);
  localStorage.setItem("vf_user", JSON.stringify(authData.user));
  localStorage.setItem("vf_shop", JSON.stringify(authData.shop));
}

export function clearAuthSession() {
  if (typeof window === "undefined") return;
  localStorage.removeItem("vf_token");
  localStorage.removeItem("vf_user");
  localStorage.removeItem("vf_shop");
}

export function getStoredSession() {
  if (typeof window === "undefined") return { token: null, user: null, shop: null };
  try {
    return {
      token: localStorage.getItem("vf_token"),
      user: JSON.parse(localStorage.getItem("vf_user") || "null"),
      shop: JSON.parse(localStorage.getItem("vf_shop") || "null"),
    };
  } catch {
    return { token: null, user: null, shop: null };
  }
}

export async function apiFetch(path, options = {}) {
  const token = getToken();
  const res = await fetch(`${API_URL}${path}`, {
    ...options,
    headers: {
      ...(options.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(options.headers || {}),
    },
  });
  if (res.status === 401 && typeof window !== "undefined" && !path.startsWith("/api/auth/")) {
    clearAuthSession();
    window.location.href = "/login";
    throw new Error("Session expired. Please log in again.");
  }
  if (!res.ok) {
    let detail = "Request failed";
    try {
      const err = await res.json();
      detail = err.detail || detail;
    } catch (_) {}
    throw new Error(detail);
  }
  return res.json();
}

export function formatINR(amount = 0) {
  return `₹${Number(amount || 0).toLocaleString("en-IN", {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  })}`;
}

export function formatDate(isoStr) {
  if (!isoStr) return "-";
  try {
    return new Date(isoStr).toLocaleDateString("en-IN", {
      day: "2-digit",
      month: "short",
      year: "numeric",
    });
  } catch {
    return String(isoStr).slice(0, 10);
  }
}
