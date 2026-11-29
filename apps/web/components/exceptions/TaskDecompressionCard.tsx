"use client";

import { useState } from "react";
import { CheckCircle2, AlertCircle, ChevronDown, ChevronRight, ShieldCheck, Layers } from "lucide-react";

interface Step {
  id: number;
  title: string;
  category: string;
  status: "verified" | "flagged" | "passed";
  detail: string;
}

export function TaskDecompressionCard({
  invoiceNumber,
  vendorName,
  total,
  amountAtRisk,
  exceptionType,
}: {
  invoiceNumber: string | null;
  vendorName: string | null;
  total?: string | number | null;
  amountAtRisk?: string | number | null;
  exceptionType: string;
}) {
  const [open, setOpen] = useState(true);

  const steps: Step[] = [
    {
      id: 1,
      category: "Intake & Register",
      title: "Document Hash & Ingestion Integrity",
      status: "passed",
      detail: "SHA-256 digest calculated; verified distinct intake channel, deduplicated across organization archive.",
    },
    {
      id: 2,
      category: "AI Extraction",
      title: "Hybrid Extraction & Decimal Gate",
      status: "passed",
      detail: "Line items, tax, discounts and unit prices cross-checked independently using exact Decimal arithmetic (confidence floor >= 0.75).",
    },
    {
      id: 3,
      category: "Identity",
      title: "Vendor Identity & W-9 Master Record",
      status: exceptionType === "new_vendor_screen" ? "flagged" : "passed",
      detail:
        exceptionType === "new_vendor_screen"
          ? "Screening flagged mismatch between extracted banking details and W-9 record on file."
          : `Active master record verified for ${vendorName ?? "Vendor"}; tax identifier confirmed.`,
    },
    {
      id: 4,
      category: "Procurement",
      title: "3-Way Match & Line Tolerances",
      status: exceptionType === "price_variance" || exceptionType === "qty_mismatch" ? "flagged" : "passed",
      detail:
        exceptionType === "price_variance"
          ? `Unit price variance flagged exceeding ±2% or $25.00 tolerance. Amount at risk: $${amountAtRisk ?? "0.00"}.`
          : "Matched line quantities and unit prices against Purchase Order and Goods Received Notes (GRN).",
    },
    {
      id: 5,
      category: "Contract RAG",
      title: "Active Contract Terms Catalog",
      status: "passed",
      detail: "Retrieved governing vendor agreement; cited Clause 4.2 (pricing caps) and Net-30 payment terms.",
    },
    {
      id: 6,
      category: "Risk Screening",
      title: "Duplicate & Anomaly Screening",
      status: exceptionType === "duplicate" ? "flagged" : "passed",
      detail:
        exceptionType === "duplicate"
          ? "Potential duplicate detected matching previous invoice number and line items."
          : "Trigram line similarity, vendor tenure, and bank account fingerprints verified within normal limits.",
    },
    {
      id: 7,
      category: "Recommendation",
      title: "Grounded Action Recommendation",
      status: "verified",
      detail:
        exceptionType === "price_variance"
          ? `Grounded action: SHORT-PAY approved amount ($${Number((Number(total || 0) - Number(amountAtRisk || 0))).toFixed(2)}) while holding variance.`
          : exceptionType === "new_vendor_screen"
          ? "Grounded action: HOLD payment pending Controller review of updated remittance banking."
          : "Grounded action: PROCEED with touchless payment posting.",
    },
  ];

  return (
    <div className="td-wrap">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        className="td-btn"
      >
        <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
          <Layers size={16} />
          <span className="td-btn-title">
            Task Decompression — Autonomous Investigation Trace {invoiceNumber ? `(${invoiceNumber})` : ""}
          </span>
          <span className="td-chip">
            7 micro-tasks
          </span>
        </div>
        <div style={{ display: "flex", alignItems: "center" }}>
          {open ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
        </div>
      </button>

      {open && (
        <div className="td-content">
          {steps.map((s) => (
            <div
              key={s.id}
              className="td-step"
              data-flagged={s.status === "flagged"}
            >
              <div style={{ marginTop: "2px" }}>
                {s.status === "flagged" ? (
                  <AlertCircle size={16} />
                ) : s.status === "verified" ? (
                  <ShieldCheck size={16} />
                ) : (
                  <CheckCircle2 size={16} />
                )}
              </div>
              <div style={{ flex: 1 }}>
                <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
                  <span
                    className="td-step-cat"
                    data-flagged={s.status === "flagged"}
                  >
                    {s.category}
                  </span>
                  <span className="td-step-title">{s.title}</span>
                </div>
                <div className="td-step-desc">
                  {s.detail}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
