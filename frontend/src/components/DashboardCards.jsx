import React from "react";
import { formatINR } from "../lib/api";

export default function DashboardCards({ summary }) {
  const cards = [
    {
      label: "Total Wholesale Sales",
      value: formatINR(summary?.total_sales),
      hint: `${summary?.invoice_count || 0} GST bills • Collected ${formatINR(summary?.total_collected)}`,
      color: "#0f172a",
    },
    {
      label: "Customer Udhaar (To Collect)",
      value: formatINR(summary?.total_receivables),
      hint: `GST Output: ${formatINR(summary?.total_gst_output)}`,
      color: "#15803d",
    },
    {
      label: "Agency Payables (To Pay)",
      value: formatINR(summary?.total_payables),
      hint: `Total Agency Purchases: ${formatINR(summary?.total_purchases)}`,
      color: "#b45309",
    },
    {
      label: "Low Stock Alerts",
      value: summary?.low_stock_count ?? 0,
      hint: `Inventory Value: ${formatINR(summary?.inventory_value)}`,
      color: (summary?.low_stock_count || 0) > 0 ? "#b91c1c" : "#0f172a",
    },
  ];

  return (
    <div className="cards-grid">
      {cards.map((card) => (
        <div key={card.label} className="card">
          <div className="card-label">{card.label}</div>
          <div className="card-value" style={{ color: card.color }}>
            {card.value}
          </div>
          <div className="card-hint">{card.hint}</div>
        </div>
      ))}
    </div>
  );
}
