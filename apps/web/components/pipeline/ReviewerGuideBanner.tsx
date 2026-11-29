"use client";

import Link from "next/link";
import { useState } from "react";
import { Sparkles, CheckCircle2, ShieldAlert, FileText, Upload, Zap } from "lucide-react";
import styles from "./guide.module.css";

export function ReviewerGuideBanner({ orgSlug }: { orgSlug: string }) {
  const [minimized, setMinimized] = useState(false);

  return (
    <div className={styles.guideBanner}>
      <div className={styles.guideHeader}>
        <div className={styles.guideTitleRow}>
          <div className={styles.guideIconBox}>
            <Sparkles size={20} />
          </div>
          <div>
            <h2 className={styles.guideTitle}>
              InvoiceIQ — Autonomous AP Analyst (Zamp PS-1 Guide)
            </h2>
            <p className={styles.guideSubtitle}>
              Upload any invoice PDF to run real-time 3-way matching, tolerance checks, contract verification and ERP export.
            </p>
          </div>
        </div>

        <div className={styles.guideControls}>
          <Link href="/capture?desktop=1" className={styles.uploadActionBtn}>
            <Upload size={15} />
            <span>Upload Test Invoice</span>
          </Link>
          <button
            type="button"
            onClick={() => setMinimized((m) => !m)}
            className={styles.toggleBtn}
          >
            {minimized ? "Show Guide" : "Hide Guide"}
          </button>
        </div>
      </div>

      {!minimized && (
        <div className={styles.guideBody}>
          <div className={styles.guideGrid}>
            <div className={styles.guideCard}>
              <div className={styles.cardHead}>
                <CheckCircle2 size={16} />
                <span>1. Touchless Match</span>
              </div>
              <p className={styles.cardDesc}>
                Exact unit prices match PO + goods received. Auto-approves and generates ERP payload immediately.
              </p>
            </div>

            <div className={styles.guideCard}>
              <div className={styles.cardHead}>
                <Zap size={16} />
                <span>2. Contract Ceiling Hold</span>
              </div>
              <p className={styles.cardDesc}>
                Invoice price exceeds master services agreement cap. Holds payment and cites clause evidence.
              </p>
            </div>

            <div className={styles.guideCard}>
              <div className={styles.cardHead}>
                <ShieldAlert size={16} />
                <span>3. Fraud / Bank Risk</span>
              </div>
              <p className={styles.cardDesc}>
                Mismatched banking details or suspicious vendor changes trigger immediate quarantine hold.
              </p>
            </div>

            <div className={styles.guideCard}>
              <div className={styles.cardHead}>
                <FileText size={16} />
                <span>4. Audit & ERP Export</span>
              </div>
              <p className={styles.cardDesc}>
                Export structured ERP batches (NetSuite, SAP, QuickBooks) with SHA-256 audit logs.
              </p>
            </div>
          </div>

          <div className={styles.guideFoot}>
            <span>
              💡 <strong>Quick Test:</strong> Click <strong>Upload Test Invoice</strong> to test sample PDFs or drag & drop files from <code>sample_invoices/</code>.
            </span>
            <div className={styles.guideFootLinks}>
              <Link href={`/o/${orgSlug}/exceptions`} className={styles.guideFootLink}>
                View Exceptions &rarr;
              </Link>
              <Link href={`/o/${orgSlug}/invoices`} className={styles.guideFootLink}>
                View Invoices &rarr;
              </Link>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
