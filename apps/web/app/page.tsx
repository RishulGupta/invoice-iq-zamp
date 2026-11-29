"use client";

import { Fragment, useCallback, useEffect, useState } from "react";
import { ArrowUpRight, Check, ClipboardCheck, FileCheck, FileText, ListChecks, RefreshCw, ScanText, Search, Upload } from "lucide-react";
import Decimal from "decimal.js";
import styles from "./demo.module.css";

const stages = {
  intake: "Receive invoice", extraction: "Read invoice", review: "Review extraction",
  enrichment: "Find vendor and PO", screening: "Check for risks", match: "Match PO and receipt",
  approval: "Review payment", posting: "Post to sandbox ERP", notify: "Send notice", close: "Close run",
};

type Run = {
  id: string; run_number: number; filename: string | null; status: string; stage: keyof typeof stages;
  started_at: string; invoice_number: string | null; vendor: string | null;
  currency: string | null; total: string | null; po_number: string | null;
  match_verdict: string | null; expected_total: string | null;
  exception_type: string | null; reason: string | null;
  action: string | null; pay_amount: string | null; hold_amount: string | null; bill_id: string | null;
};
type RunDetail = {
  run: Run;
  events: { stage: keyof typeof stages; status: string; summary: string | null; at: string }[];
  fields: { field: string; value: string | null }[];
  match_lines?: {
    line_no: number; description: string; qty: string; uom: string | null; unit_price: string;
    expected_unit_price: string | null; expected_source: string | null; delta_amount: string | null;
  }[];
};

const samples = [
  { title: "Matched invoice", filename: "01-matched.pdf" },
  { title: "Price variance", filename: "02-price-variance.pdf" },
  { title: "Missing invoice number", filename: "03-missing-number.pdf" },
  { title: "Unknown PO reference", filename: "08-unknown-po-reference.pdf" },
  { title: "PO number omitted", filename: "09-po-number-omitted.pdf" },
  { title: "Missing invoice date", filename: "10-missing-invoice-date.pdf" },
];

const filters = ["All runs", "Posted", "Needs review"] as const;
type Filter = (typeof filters)[number];

const phases = [
  { name: "Receive", stages: ["intake"], icon: Upload },
  { name: "Extract", stages: ["extraction", "review"], icon: ScanText },
  { name: "Validate", stages: ["enrichment", "screening"], icon: ListChecks },
  { name: "Match", stages: ["match"], icon: ClipboardCheck },
  { name: "Decide", stages: ["approval", "posting", "notify", "close"], icon: FileCheck },
];

const phaseLabels: Record<string, string> = {
  started: "In progress", resumed: "In progress", succeeded: "Complete",
  failed: "Failed", waiting: "Needs review", skipped: "Skipped", pending: "Pending",
};

function workflowState(run: Run, events: RunDetail["events"], phaseStages: string[]) {
  if (phaseStages.includes(run.stage)) {
    if (run.status === "running") return "started";
    if (run.status === "waiting") return "waiting";
    if (run.status === "failed") return "failed";
  }
  const records = events.filter((event) => phaseStages.includes(event.stage));
  const last = records.at(-1);
  if (last?.status === "skipped" && last.stage === "intake" && records.some((e) => e.status === "succeeded")) {
    return "succeeded";
  }
  return last?.status ?? "pending";
}

function rate(value: string | null, currency: string | null) {
  if (value === null) return "-";
  const decimal = new Decimal(value);
  return amount(decimal.toFixed(Math.max(2, decimal.decimalPlaces())), currency);
}

function label(value: string) {
  return value.replaceAll("_", " ");
}

function amount(value: string | null, currency: string | null) {
  return value === null ? "—" : [currency, value].filter(Boolean).join(" ");
}

function outcome(run: Run) {
  if (run.bill_id) return "Posted to sandbox";
  if (run.action) return label(run.action);
  if (run.status === "waiting") return "Needs review";
  if (run.status === "succeeded") return "Completed";
  return label(run.status);
}

async function read<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  const json = await response.json().catch(() => null);
  if (!response.ok || !json) throw new Error(json?.error ?? "The request could not be completed.");
  return json as T;
}

export default function HomePage() {
  const [file, setFile] = useState<File>();
  const [submitting, setSubmitting] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const [duplicate, setDuplicate] = useState<{ runId: string | null }>();
  const [sampleLoading, setSampleLoading] = useState("");
  const [dragging, setDragging] = useState(false);
  const [filter, setFilter] = useState<Filter>("All runs");
  const [query, setQuery] = useState("");
  const [runs, setRuns] = useState<Run[]>();
  const [historyError, setHistoryError] = useState("");
  const [selection, setSelection] = useState("");
  const [detail, setDetail] = useState<RunDetail>();
  const [detailError, setDetailError] = useState("");

  const loadRuns = useCallback(async () => {
    try {
      setRuns((await read<{ runs: Run[] }>("/api/runs")).runs);
      setHistoryError("");
    } catch (error) {
      setHistoryError((error as Error).message);
    }
  }, []);

  useEffect(() => {
    const timer = setTimeout(loadRuns, 0);
    return () => clearTimeout(timer);
  }, [loadRuns]);

  useEffect(() => {
    if (!selection) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let previousStatus: string | undefined;
    const poll = async () => {
      try {
        const data = await read<RunDetail>("/api/runs/" + selection, {
          method: "POST",
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        setDetail(data);
        setDetailError("");
        if (data.run.status !== "running") {
          if (previousStatus !== data.run.status) void loadRuns();
          // Analysts may resolve a parked item in the authenticated workspace.
          if (data.run.status !== "waiting") return;
        }
        previousStatus = data.run.status;
        timer = setTimeout(poll, data.run.status === "waiting" ? 5000 : 1000);
      } catch (error) {
        if (controller.signal.aborted) return;
        setDetailError((error as Error).message);
        timer = setTimeout(poll, 3000);
      }
    };
    void poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [selection, loadRuns]);

  function openRun(id: string) {
    if (id !== selection) {
      setDetail(undefined);
      setDetailError("");
      setSelection(id);
    }
    requestAnimationFrame(() => {
      document.getElementById("run-title")?.focus({ preventScroll: true });
      document.getElementById("selected-run")?.scrollIntoView({ block: "start" });
    });
  }

  function chooseFile(nextFile?: File) {
    setFile(nextFile);
    setUploadError("");
    setDuplicate(undefined);
  }

  async function chooseSample(filename: string) {
    setSampleLoading(filename);
    setUploadError("");
    try {
      const response = await fetch("/samples/" + filename);
      if (!response.ok) throw new Error("The sample PDF could not be loaded.");
      chooseFile(new File([await response.blob()], filename, { type: "application/pdf" }));
    } catch (error) {
      setUploadError((error as Error).message);
    } finally {
      setSampleLoading("");
    }
  }

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) return;
    setUploadError("");
    setDuplicate(undefined);
    if (!/\.(pdf|jpe?g|png|webp)$/i.test(file.name) || file.size === 0 || file.size > 4 * 1024 * 1024) {
      setUploadError("Choose a PDF, JPG, PNG or WebP file between 1 byte and 4 MB.");
      return;
    }
    setSubmitting(true);
    try {
      const result = await read<{ run_id: string | null; redelivered: boolean }>(
        "/api/demo/upload?filename=" + encodeURIComponent(file.name),
        { method: "POST", headers: { "content-type": "application/octet-stream" }, body: file },
      );
      if (result.redelivered) {
        setDuplicate({ runId: result.run_id });
      }
      if (result.run_id) openRun(result.run_id);
      void loadRuns();
    } catch (error) {
      setUploadError((error as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  const run = detail?.run;
  const events = detail?.events ?? [];
  const search = query.trim().toLowerCase().replace(/^#/, "");
  const visibleRuns = runs?.filter((item) => {
    const passesFilter = filter === "All runs" || (filter === "Posted" ? Boolean(item.bill_id) : item.status === "waiting");
    return passesFilter && [item.run_number, item.filename, item.invoice_number, item.vendor, item.po_number]
      .some((value) => value != null && String(value).toLowerCase().includes(search));
  });
  const missingNumber = run?.exception_type === "extraction_review" && !run.invoice_number;
  const busy = submitting || Boolean(sampleLoading);

  return (
    <div className={styles.workspace}>
      <header className={styles.topbar}>
        <div className={styles.topbarInner}>
          <a href="#invoice-review" className={styles.brand}><span><FileCheck size={18} aria-hidden="true" /></span> InvoiceIQ</a>
          <nav aria-label="Workspace">
            <a href="#upload-title">Upload</a>
            <a href="#history-title">Run history</a>
          </nav>
        </div>
      </header>
      <main className={styles.main}>
      <div className={styles.header}>
        <h1 id="invoice-review">Invoice review</h1>
        <p>Check supplier invoices against purchase orders and see which ones need attention.</p>
      </div>

      <section className={styles.panel} aria-labelledby="upload-title">
        <h2 id="upload-title">Upload invoice</h2>
        <div className={styles.intake}>
          <form onSubmit={submit}>
            <label
              className={styles.dropzone}
              data-dragging={dragging}
              onDragOver={(event) => { event.preventDefault(); if (!busy) setDragging(true); }}
              onDragLeave={() => setDragging(false)}
              onDrop={(event) => {
                event.preventDefault();
                setDragging(false);
                if (!busy) chooseFile(event.dataTransfer.files[0]);
              }}
            >
              <Upload size={22} aria-hidden="true" />
              <span>{file?.name ?? "Drop an invoice here or browse"}</span>
              <small>PDF, JPG, PNG or WebP. Use synthetic documents only.</small>
              <input aria-label="Invoice file" type="file" accept=".pdf,.png,.jpg,.jpeg,.webp" disabled={busy}
                onChange={(event) => { chooseFile(event.target.files?.[0]); event.target.value = ""; }} />
            </label>
            <button type="submit" className={styles.primary} disabled={!file || busy}>
              {submitting ? "Submitting..." : "Process invoice"} <ArrowUpRight size={16} aria-hidden="true" />
            </button>
          </form>
          <div className={styles.samples}>
            <h3>Try a sample</h3>
            {samples.map(({ title, filename }) => (
              <button key={filename} type="button" disabled={busy} aria-pressed={file?.name === filename}
                onClick={() => void chooseSample(filename)}>
                <FileText size={16} aria-hidden="true" />
                {sampleLoading === filename ? "Loading sample..." : title}
                <ArrowUpRight size={15} aria-hidden="true" />
              </button>
            ))}
          </div>
        </div>
        {uploadError && <p role="alert" className={styles.error}>{uploadError}</p>}
        {duplicate && <p role="status" className={styles.notice}>
          Duplicate upload. This exact file was already received.
          {duplicate.runId && duplicate.runId === selection && <> <a href="#selected-run">View the original run</a></>}
        </p>}
      </section>

      {selection && <section id="selected-run" className={styles.panel} aria-labelledby="run-title">
        <div className={styles.sectionHeader}>
          <h2 id="run-title" tabIndex={-1}>{run ? "Run #" + run.run_number : "Invoice run"}</h2>
          {run?.filename && <small>{run.filename}</small>}
        </div>
        {detailError && <p role="alert" className={styles.error}>{detailError}</p>}
        {!run && !detailError && <p role="status">Loading run...</p>}
        {run && <>
          <div className={styles.decision} data-status={run.status}>
            <div aria-live="polite">
              <h3>{outcome(run)}</h3>
              {missingNumber && <strong>Invoice number missing</strong>}
              {run.reason && <p>{run.reason}</p>}
              {run.status === "running" && <p>Current stage: {stages[run.stage]}</p>}
              {run.status === "failed" && <p>The pipeline stopped. Review the activity for details.</p>}
            </div>
            <dl className={styles.metrics}>
              {run.total !== null && <div><dt>Invoiced</dt><dd>{amount(run.total, run.currency)}</dd></div>}
              {run.expected_total !== null && <div><dt>Expected</dt><dd>{amount(run.expected_total, run.currency)}</dd></div>}
              {run.hold_amount !== null && <div><dt>Recommended hold</dt><dd>{amount(run.hold_amount, run.currency)}</dd></div>}
              {run.pay_amount !== null && <div><dt>Recommended pay</dt><dd>{amount(run.pay_amount, run.currency)}</dd></div>}
            </dl>
            {run.status === "waiting" && <p><strong>Next step</strong> {missingNumber
              ? "Confirm the invoice number with the supplier."
              : "Have an authorized reviewer check the exception before releasing payment."}</p>}
          </div>
          <ol className={styles.phases} aria-label="Processing stages">
            {phases.map(({ name, stages: phaseStages, icon: Icon }) => {
              const state = workflowState(run, events, phaseStages);
              return <li key={name} data-state={state} aria-current={phaseStages.includes(run.stage) ? "step" : undefined}>
                <span className={styles.phaseIcon}>{state === "succeeded" ? <Check size={16} aria-hidden="true" /> : <Icon size={16} aria-hidden="true" />}</span>
                <div><strong>{name}</strong><small>{phaseLabels[state] ?? label(state)}</small></div>
              </li>;
            })}
          </ol>
          <div className={styles.runGrid}>
            <div>
              <h3>Decision evidence</h3>
              <dl className={styles.fields}>
                {run.po_number && <><dt>Matched PO</dt><dd>{run.po_number}</dd></>}
                {run.match_verdict && <><dt>Match result</dt><dd>{label(run.match_verdict)}</dd></>}
                {run.bill_id && <><dt>Sandbox bill</dt><dd>{run.bill_id}</dd></>}
              </dl>
              {!!detail.match_lines?.length && <div className={styles.tableWrap}>
                <table aria-label="Line item comparison">
                  <thead><tr><th scope="col">Item</th><th scope="col">Billed rate</th><th scope="col">Expected rate</th><th scope="col">Difference</th></tr></thead>
                  <tbody>{detail.match_lines.map((line) => <tr key={line.line_no}>
                    <th scope="row">{line.description}<small>{line.qty} {line.uom}</small></th>
                    <td>{rate(line.unit_price, run.currency)}</td>
                    <td>{rate(line.expected_unit_price, run.currency)}{line.expected_source && <small>{label(line.expected_source)}</small>}</td>
                    <td>{amount(line.delta_amount, run.currency)}</td>
                  </tr>)}</tbody>
                </table>
              </div>}
              {!!detail.fields.length && <details className={styles.extracted}>
                <summary>Extracted invoice fields</summary>
                <dl className={styles.fields}>
                  {detail.fields.map((field) => <Fragment key={field.field}>
                    <dt>{label(field.field)}</dt><dd>{field.value ?? "Missing"}</dd>
                  </Fragment>)}
                </dl>
              </details>}
            </div>
            <div>
              <h3>Run activity</h3>
              {!events.length && <p>Waiting for the first recorded stage.</p>}
              <ol className={styles.timeline}>
                {events.map((event, index) => <li key={index} data-status={event.status}>
                  <details>
                    <summary><strong>{stages[event.stage] ?? label(event.stage)}</strong>
                      <span>{label(event.status)}</span></summary>
                    {event.summary && <p>{event.summary}</p>}
                    <small><time dateTime={event.at}>{new Date(event.at).toLocaleTimeString()}</time></small>
                  </details>
                </li>)}
              </ol>
            </div>
          </div>
        </>}
      </section>}

      <section className={styles.panel} aria-labelledby="history-title">
        <div className={styles.sectionHeader}>
          <h2 id="history-title">Run history</h2>
          <button type="button" onClick={() => void loadRuns()}><RefreshCw size={14} aria-hidden="true" /> Refresh</button>
        </div>
        <div className={styles.historyTools}>
          <div className={styles.filters} role="group" aria-label="Filter run history">
            {filters.map((name) => <button key={name} type="button" aria-pressed={name === filter}
              onClick={() => setFilter(name)}>{name}</button>)}
          </div>
          <label className={styles.search}>
            <Search size={16} aria-hidden="true" />
            <input type="search" aria-label="Search run history" placeholder="Invoice, vendor, PO or run #"
              value={query} onChange={(event) => setQuery(event.target.value)} />
          </label>
        </div>
        {historyError && <p role="alert" className={styles.error}>{historyError}</p>}
        {!runs && !historyError && <p role="status">Loading history...</p>}
        {runs?.length === 0 && <p>No runs yet. Process an invoice to start.</p>}
        {!!runs?.length && visibleRuns?.length === 0 && <p>No recent runs match your search and filters.</p>}
        {!!visibleRuns?.length && <div className={styles.tableWrap}><table>
          <thead><tr><th scope="col">Invoice</th><th scope="col">Vendor</th><th scope="col">PO</th><th scope="col">Total</th><th scope="col">Outcome</th><th scope="col">Started</th></tr></thead>
          <tbody>{visibleRuns.map((item) => <tr key={item.id} data-selected={selection === item.id}>
            <td><button type="button" className={styles.runLink} onClick={() => openRun(item.id)}>
              #{item.run_number} / {item.filename ?? item.invoice_number ?? "Invoice"}
            </button></td>
            <td>{item.vendor ?? "-"}</td>
            <td>{item.po_number ?? "-"}</td>
            <td>{amount(item.total, item.currency)}</td>
            <td><span className={styles.status} data-status={item.status}>{outcome(item)}</span></td>
            <td><time dateTime={item.started_at}>{new Date(item.started_at).toLocaleString()}</time></td>
          </tr>)}</tbody>
        </table></div>}
      </section>
      </main>
    </div>
  );
}
