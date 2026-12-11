import React, { useEffect, useState } from "react";
import BillScannerModal from "../components/BillScannerModal";
import { apiFetch, formatDate, formatINR } from "../lib/api";

const BASE_UNIT_OPTIONS = [
  { value: "kg", label: "Kilogram (kg)" },
  { value: "g", label: "Gram (g)" },
  { value: "litre", label: "Litre (L)" },
  { value: "ml", label: "Millilitre (ml)" },
  { value: "pcs", label: "Pieces (pcs)" },
  { value: "packet", label: "Packet (pkt)" },
  { value: "bottle", label: "Bottle (btl)" },
  { value: "bag", label: "Bag" },
  { value: "box", label: "Box" },
  { value: "dozen", label: "Dozen (dz)" },
  { value: "quintal", label: "Quintal (qtl)" },
  { value: "meter", label: "Meter (m)" },
];

const PACK_UNIT_OPTIONS = [
  { value: "bag", label: "Bag" },
  { value: "sack", label: "Sack / Bori" },
  { value: "carton", label: "Carton / Peti" },
  { value: "can", label: "Can / Tin" },
  { value: "drum", label: "Drum / Barrel" },
  { value: "box", label: "Box" },
  { value: "crate", label: "Crate" },
  { value: "bundle", label: "Bundle" },
  { value: "loose", label: "Loose (1:1 Base Unit)" },
];

export default function InventoryPage() {
  const [tab, setTab] = useState("STOCK");
  const [items, setItems] = useState([]);
  const [movements, setMovements] = useState([]);
  const [search, setSearch] = useState("");
  const [lowOnly, setLowOnly] = useState(false);
  const [scannerOpen, setScannerOpen] = useState(false);
  const [showAdd, setShowAdd] = useState(false);
  const [error, setError] = useState("");
  const [form, setForm] = useState({
    sku: "",
    name: "",
    hsn_code: "1512",
    gst_rate: 5,
    base_unit: "kg",
    pack_unit: "bag",
    units_per_pack: 25,
    stock_in_base_units: 0,
    reorder_level: 10,
    purchase_price: 0,
    wholesale_price: 0,
  });

  const loadData = async () => {
    const params = new URLSearchParams();
    if (search.trim()) params.set("search", search.trim());
    if (lowOnly) params.set("low_stock_only", "true");
    const [stockData, moveData] = await Promise.all([
      apiFetch(`/api/stock/?${params.toString()}`),
      apiFetch("/api/stock/movements"),
    ]);
    setItems(stockData);
    setMovements(moveData);
  };

  useEffect(() => {
    loadData();
  }, [search, lowOnly]);

  const handleAddProduct = async (e) => {
    e.preventDefault();
    setError("");
    try {
      await apiFetch("/api/stock/", {
        method: "POST",
        body: JSON.stringify({
          ...form,
          gst_rate: Number(form.gst_rate),
          units_per_pack: Number(form.units_per_pack) || 1,
          stock_in_base_units: Number(form.stock_in_base_units) || 0,
          reorder_level: Number(form.reorder_level) || 0,
          purchase_price: Number(form.purchase_price) || 0,
          wholesale_price: Number(form.wholesale_price) || 0,
        }),
      });
      setShowAdd(false);
      setForm({
        sku: "",
        name: "",
        hsn_code: "1512",
        gst_rate: 5,
        base_unit: "kg",
        pack_unit: "bag",
        units_per_pack: 25,
        stock_in_base_units: 0,
        reorder_level: 10,
        purchase_price: 0,
        wholesale_price: 0,
      });
      loadData();
    } catch (err) {
      setError(err.message);
    }
  };

  const quickRestock = async (id, packs) => {
    await apiFetch(`/api/stock/${id}/adjust`, {
      method: "POST",
      body: JSON.stringify({ change_packs: packs, reason: packs > 0 ? "QUICK_RESTOCK" : "MANUAL_DEDUCT" }),
    });
    loadData();
  };

  return (
    <main className="container">
      <div className="page-header">
        <div>
          <h1>Multi-Unit Wholesale Inventory</h1>
          <div className="subtitle">
            Manage items in kg, litre, grams, millilitres, pieces, bags, cans, or cartons with full movement audit trail
          </div>
        </div>
        <div className="btn-group">
          <button className="btn btn-dark" onClick={() => setScannerOpen(true)}>Record Agency Bill</button>
          <button className="btn btn-primary" onClick={() => { setError(""); setShowAdd(!showAdd); }}>
            + Add Product SKU
          </button>
        </div>
      </div>

      {showAdd && (
        <form onSubmit={handleAddProduct} className="card form-grid" style={{ marginBottom: "1.4rem" }}>
          <h3 style={{ margin: 0 }}>New Wholesale SKU</h3>
          {error && <div className="alert alert-error">{error}</div>}
          <div className="form-row">
            <div>
              <label>SKU / Product Code</label>
              <input placeholder="e.g. DAL-TOOR-01" value={form.sku} onChange={(e) => setForm({ ...form, sku: e.target.value })} required />
            </div>
            <div>
              <label>Product Name</label>
              <input placeholder="e.g. Toor Dal / Sunflower Oil" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
            </div>
          </div>

          <div className="form-row">
            <div>
              <label>Primary Measurement Unit (kg, litre, pcs, etc.)</label>
              <select value={form.base_unit} onChange={(e) => setForm({ ...form, base_unit: e.target.value })}>
                {BASE_UNIT_OPTIONS.map((u) => (
                  <option key={u.value} value={u.value}>{u.label}</option>
                ))}
              </select>
            </div>
            <div>
              <label>Bulk / Packaging Unit</label>
              <select
                value={form.pack_unit}
                onChange={(e) => {
                  const val = e.target.value;
                  setForm({
                    ...form,
                    pack_unit: val,
                    units_per_pack: val === "loose" ? 1 : form.units_per_pack,
                  });
                }}
              >
                {PACK_UNIT_OPTIONS.map((p) => (
                  <option key={p.value} value={p.value}>{p.label}</option>
                ))}
              </select>
            </div>
          </div>

          <div className="form-row">
            <div>
              <label>Quantity of {form.base_unit} per 1 {form.pack_unit}</label>
              <input
                type="number"
                step="0.01"
                min="0.01"
                value={form.units_per_pack}
                onChange={(e) => setForm({ ...form, units_per_pack: e.target.value })}
                required
              />
            </div>
            <div>
              <label>Opening Stock (in {form.base_unit})</label>
              <input
                type="number"
                step="0.01"
                min="0"
                value={form.stock_in_base_units}
                onChange={(e) => setForm({ ...form, stock_in_base_units: e.target.value })}
              />
            </div>
          </div>

          <div className="form-row">
            <div>
              <label>HSN Code</label>
              <input value={form.hsn_code} onChange={(e) => setForm({ ...form, hsn_code: e.target.value })} />
            </div>
            <div>
              <label>GST Rate (%)</label>
              <select value={form.gst_rate} onChange={(e) => setForm({ ...form, gst_rate: e.target.value })}>
                <option value="0">0%</option>
                <option value="5">5%</option>
                <option value="12">12%</option>
                <option value="18">18%</option>
                <option value="28">28%</option>
              </select>
            </div>
          </div>

          <div className="form-row">
            <div>
              <label>Agency Purchase Rate per 1 {form.base_unit} (₹)</label>
              <input type="number" step="0.01" min="0" value={form.purchase_price} onChange={(e) => setForm({ ...form, purchase_price: e.target.value })} required />
            </div>
            <div>
              <label>Wholesale Sell Rate per 1 {form.base_unit} (₹)</label>
              <input type="number" step="0.01" min="0" value={form.wholesale_price} onChange={(e) => setForm({ ...form, wholesale_price: e.target.value })} required />
            </div>
          </div>

          <div className="form-row">
            <div>
              <label>Low-Stock Reorder Alert Level (in {form.base_unit})</label>
              <input type="number" step="0.01" min="0" value={form.reorder_level} onChange={(e) => setForm({ ...form, reorder_level: e.target.value })} />
            </div>
            <div style={{ display: "flex", alignItems: "flex-end" }}>
              <button type="submit" className="btn btn-primary" style={{ width: "100%", justifyContent: "center" }}>
                Save Product SKU
              </button>
            </div>
          </div>
        </form>
      )}

      <div className="card">
        <div className="toolbar-row">
          <div className="btn-group">
            <button className={`btn btn-sm ${tab === "STOCK" ? "btn-primary" : ""}`} onClick={() => setTab("STOCK")}>Stock Catalogue ({items.length})</button>
            <button className={`btn btn-sm ${tab === "AUDIT" ? "btn-primary" : ""}`} onClick={() => setTab("AUDIT")}>Stock Movement Audit ({movements.length})</button>
            {tab === "STOCK" && (
              <button className={`btn btn-sm ${lowOnly ? "btn-danger" : ""}`} onClick={() => setLowOnly(!lowOnly)}>
                {lowOnly ? "Showing Low Stock Only" : "Filter Low Stock"}
              </button>
            )}
          </div>
          {tab === "STOCK" && (
            <input
              className="search-input"
              placeholder="Search SKU, product, HSN..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          )}
        </div>

        {tab === "STOCK" ? (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>SKU & Product</th>
                  <th>HSN / GST</th>
                  <th>Available Stock</th>
                  <th>Wholesale Rate & Margin</th>
                  <th>Status</th>
                  <th>Quick Action</th>
                </tr>
              </thead>
              <tbody>
                {items.length === 0 ? (
                  <tr>
                    <td colSpan={6} style={{ textAlign: "center", color: "#64748b", padding: "1.5rem" }}>
                      No products in your inventory yet. Click <strong>+ Add Product SKU</strong> to add items in kg, litre, or pieces.
                    </td>
                  </tr>
                ) : (
                  items.map((item) => (
                    <tr key={item.id}>
                      <td>
                        <strong>{item.name}</strong>
                        <div className="sub-text">{item.sku} • Unit: {item.base_unit}</div>
                      </td>
                      <td>{item.hsn_code} ({item.gst_rate}%)</td>
                      <td>
                        <strong>{item.stock_in_base_units} {item.base_unit}</strong>
                        {item.units_per_pack > 1 && (
                          <div className="sub-text">
                            ({item.packs_available} {item.pack_unit}s{item.loose_units > 0 ? ` + ${item.loose_units} ${item.base_unit}` : ""} @ {item.units_per_pack} {item.base_unit}/{item.pack_unit})
                          </div>
                        )}
                      </td>
                      <td>
                        {formatINR(item.wholesale_price)} / {item.base_unit}
                        <div className="sub-text">
                          {item.units_per_pack > 1 ? `${formatINR(item.pack_wholesale_price)}/${item.pack_unit} • ` : ""}+{item.margin_pct}% margin
                        </div>
                      </td>
                      <td>
                        <span className={`badge ${item.is_low_stock ? "badge-red" : "badge-green"}`}>
                          {item.is_low_stock ? "LOW STOCK" : "HEALTHY"}
                        </span>
                      </td>
                      <td>
                        <button className="btn btn-sm" onClick={() => quickRestock(item.id, 1)}>
                          +1 {item.pack_unit} ({item.units_per_pack} {item.base_unit})
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Product</th>
                  <th>Change</th>
                  <th>Reason</th>
                </tr>
              </thead>
              <tbody>
                {movements.length === 0 ? (
                  <tr>
                    <td colSpan={4} style={{ textAlign: "center", color: "#64748b", padding: "1.2rem" }}>
                      No stock movements logged yet.
                    </td>
                  </tr>
                ) : (
                  movements.map((m) => (
                    <tr key={m.id}>
                      <td className="sub-text">{formatDate(m.created_at)}</td>
                      <td><strong>{m.product_name}</strong> <span className="sub-text">({m.sku})</span></td>
                      <td>
                        <span className={`badge ${m.change_qty > 0 ? "badge-green" : "badge-amber"}`}>
                          {m.change_qty > 0 ? `+${m.change_qty}` : m.change_qty} {m.base_unit}
                        </span>
                      </td>
                      <td>{m.reason}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <BillScannerModal isOpen={scannerOpen} onClose={() => setScannerOpen(false)} onCommitted={loadData} />
    </main>
  );
}
