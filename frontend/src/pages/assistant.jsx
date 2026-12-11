import React, { useState } from "react";
import { apiFetch } from "../lib/api";

const PROMPTS = [
  "Which products are low stock?",
  "Which customers should I collect from?",
  "Which suppliers do I need to pay?",
  "Show my GST summary and E-Way bills",
];

export default function AssistantPage() {
  const [question, setQuestion] = useState("");
  const [history, setHistory] = useState([
    {
      role: "assistant",
      text: "Namaste! Ask me about low stock alerts, customer udhaar collections, agency payables, or GST compliance.",
    },
  ]);
  const [loading, setLoading] = useState(false);

  const ask = async (qText) => {
    const query = (qText || question).trim();
    if (!query) return;
    setHistory((prev) => [...prev, { role: "user", text: query }]);
    setQuestion("");
    setLoading(true);
    try {
      const res = await apiFetch("/api/ai/assistant", {
        method: "POST",
        body: JSON.stringify({ question: query }),
      });
      setHistory((prev) => [...prev, { role: "assistant", text: res.answer }]);
    } catch (err) {
      setHistory((prev) => [...prev, { role: "assistant", text: `Error: ${err.message}` }]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="container">
      <div className="page-header">
        <div>
          <h1>AI Business Copilot</h1>
          <div className="subtitle">Instant insights across your inventory, receivables, payables, and GST filings</div>
        </div>
      </div>

      <div className="card" style={{ maxWidth: "820px" }}>
        <div className="btn-group" style={{ marginBottom: "1rem" }}>
          {PROMPTS.map((p) => (
            <button key={p} type="button" className="btn btn-sm" onClick={() => ask(p)}>
              {p}
            </button>
          ))}
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem", marginBottom: "1rem" }}>
          {history.map((m, idx) => (
            <div
              key={idx}
              style={{
                padding: "0.85rem 1rem",
                borderRadius: "10px",
                background: m.role === "user" ? "#2563eb" : "#f8fafc",
                color: m.role === "user" ? "#fff" : "#0f172a",
                border: m.role === "user" ? "none" : "1px solid #e2e8f0",
                whiteSpace: "pre-line",
                alignSelf: m.role === "user" ? "flex-end" : "flex-start",
                maxWidth: "88%",
              }}
            >
              {m.text}
            </div>
          ))}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            ask();
          }}
          style={{ display: "flex", gap: "0.6rem" }}
        >
          <input
            placeholder="Ask about stock, collections, payables, or GST..."
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
          />
          <button type="submit" className="btn btn-primary" disabled={loading}>
            {loading ? "Analysing..." : "Ask Copilot"}
          </button>
        </form>
      </div>
    </main>
  );
}
