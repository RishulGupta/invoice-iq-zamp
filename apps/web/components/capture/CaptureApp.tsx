"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui";
import { captureQueue, type QueuedCapture } from "./queue";
import {
  downscaleToJpeg,
  downscaleToPng,
  fetchRunStatuses,
  MAX_BYTES,
  SendError,
  sendCapture,
  type LiveRunStatus,
} from "./send";
import styles from "./capture.module.css";

export interface CaptureLocation {
  id: string;
  name: string;
  code: string;
}

export interface CaptureAppProps {
  org: { id: string; name: string; slug: string };
  locations: CaptureLocation[];
  canUpload: boolean;
  desktop: boolean;
}

type Phase =
  | { kind: "idle" }
  | { kind: "preparing" }
  | { kind: "ready" }
  | { kind: "sending" }
  | { kind: "sent"; redelivered: boolean }
  | { kind: "queued" }
  | { kind: "error"; message: string };

interface Pending {
  id: string;
  blob: Blob;
  filename: string;
  contentType: "image/jpeg" | "image/png" | "application/pdf";
  channel: "photo" | "upload";
  previewUrl: string | null;
}

interface SubmittedFile {
  localId: string;
  filename: string;
  sizeBytes: number;
  runId: string | null;
  runNumber: number | null;
  redelivered: boolean;
  error?: string;
}

function locationKey(orgId: string) {
  return `ledgic.capture.location.${orgId}`;
}

function newId(): string {
  return typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function formatSize(bytes: number): string {
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function formatRunStatus(run: LiveRunStatus): string {
  if (run.status === "failed") return `Failed${run.last_error ? ` · ${run.last_error}` : ""}`;
  if (run.status === "waiting") {
    const st = run.current_stage === "review" ? "Needs review" : `Waiting (${run.current_stage ?? "hold"})`;
    return st;
  }
  if (run.status === "succeeded") return "Completed · posted";
  if (run.current_stage) return `Running · ${run.current_stage}`;
  return "Queued";
}

export function CaptureApp({ org, locations, canUpload, desktop }: CaptureAppProps) {
  const cameraRef = useRef<HTMLInputElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const [locationId, setLocationId] = useState<string>("");
  const [pendingList, setPendingList] = useState<Pending[]>([]);
  const [submitted, setSubmitted] = useState<SubmittedFile[]>([]);
  const [runMap, setRunMap] = useState<Record<string, LiveRunStatus>>({});
  const [phase, setPhase] = useState<Phase>({ kind: "idle" });
  const [queued, setQueued] = useState(0);
  const flushing = useRef(false);

  // Remembered location (per org).
  useEffect(() => {
    try {
      const saved = window.localStorage.getItem(locationKey(org.id));
      // eslint-disable-next-line react-hooks/set-state-in-effect -- localStorage is only readable after hydration
      if (saved && locations.some((l) => l.id === saved)) setLocationId(saved);
    } catch {
      /* storage blocked: start unselected */
    }
  }, [org.id, locations]);

  function chooseLocation(id: string) {
    setLocationId(id);
    try {
      window.localStorage.setItem(locationKey(org.id), id);
    } catch {
      /* ignore */
    }
  }

  // Cleanup preview URLs on unmount.
  const pendingRef = useRef(pendingList);
  useEffect(() => {
    pendingRef.current = pendingList;
  }, [pendingList]);
  useEffect(() => {
    return () => {
      for (const p of pendingRef.current) if (p.previewUrl) URL.revokeObjectURL(p.previewUrl);
    };
  }, []);

  const refreshQueued = useCallback(async () => {
    try {
      const items = await captureQueue.all();
      setQueued(items.filter((i) => i.orgId === org.id).length);
    } catch {
      setQueued(0);
    }
  }, [org.id]);

  /** Retry everything in the offline queue. */
  const flushQueue = useCallback(async () => {
    if (flushing.current || !canUpload) return;
    flushing.current = true;
    try {
      const items = (await captureQueue.all()).filter((i) => i.orgId === org.id).sort((a, b) => a.createdAt - b.createdAt);
      for (const item of items) {
        try {
          const res = await sendCapture(item);
          await captureQueue.remove(item.id);
          setSubmitted((prev) => [
            {
              localId: item.id,
              filename: item.filename,
              sizeBytes: item.blob.size,
              runId: res.runId,
              runNumber: res.runNumber,
              redelivered: res.redelivered,
            },
            ...prev,
          ]);
        } catch (err) {
          if (err instanceof SendError && err.retryable) break;
          await captureQueue.remove(item.id);
          setPhase({ kind: "error", message: `A queued upload was rejected: ${err instanceof Error ? err.message : "unknown error"}` });
        }
      }
    } catch {
      /* IndexedDB unavailable */
    } finally {
      flushing.current = false;
      await refreshQueued();
    }
  }, [canUpload, org.id, refreshQueued]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- flushQueue only sets state after an await
    void flushQueue();
    const onOnline = () => void flushQueue();
    window.addEventListener("online", onOnline);
    return () => window.removeEventListener("online", onOnline);
  }, [flushQueue]);

  // Poll live extraction progress for active runs.
  useEffect(() => {
    const activeIds = submitted
      .map((s) => s.runId)
      .filter((id): id is string => Boolean(id))
      .filter((id) => {
        const st = runMap[id]?.status;
        return st === undefined || st === "running";
      });
    if (activeIds.length === 0) return;

    let cancelled = false;
    const poll = async () => {
      const runs = await fetchRunStatuses(activeIds);
      if (cancelled || runs.length === 0) return;
      setRunMap((prev) => {
        const next = { ...prev };
        for (const r of runs) next[r.id] = r;
        return next;
      });
    };
    void poll();
    const timer = window.setInterval(() => void poll(), 1200);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [submitted, runMap]);

  async function onPickedFiles(fileList: FileList | null, fromCamera: boolean) {
    if (!fileList || fileList.length === 0) return;
    const picked = Array.from(fileList).slice(0, 10);
    setPhase({ kind: "preparing" });
    const added: Pending[] = [];
    const errors: string[] = [];

    for (const file of picked) {
      const lower = file.name.toLowerCase();
      if (file.type === "application/pdf" || lower.endsWith(".pdf")) {
        if (file.size > MAX_BYTES) {
          errors.push(`${file.name}: PDFs must be 10 MB or smaller.`);
          continue;
        }
        added.push({
          id: newId(),
          blob: file,
          filename: file.name,
          contentType: "application/pdf",
          channel: "upload",
          previewUrl: null,
        });
        continue;
      }
      if (file.type === "image/png" || lower.endsWith(".png")) {
        try {
          const png = await downscaleToPng(file);
          if (png.size > MAX_BYTES) {
            errors.push(`${file.name}: exceeds 10 MB.`);
            continue;
          }
          added.push({
            id: newId(),
            blob: png,
            filename: file.name,
            contentType: "image/png",
            channel: fromCamera || !desktop ? "photo" : "upload",
            previewUrl: URL.createObjectURL(png),
          });
        } catch {
          errors.push(`${file.name}: PNG image couldn't be read.`);
        }
        continue;
      }
      if (file.type.startsWith("image/")) {
        try {
          const jpeg = await downscaleToJpeg(file);
          const base = file.name.replace(/\.[^.]+$/, "") || "invoice";
          added.push({
            id: newId(),
            blob: jpeg,
            filename: `${base}.jpg`,
            contentType: "image/jpeg",
            channel: fromCamera || !desktop ? "photo" : "upload",
            previewUrl: URL.createObjectURL(jpeg),
          });
        } catch {
          errors.push(`${file.name}: image couldn't be read.`);
        }
        continue;
      }
      errors.push(`${file.name}: unsupported format (send PDF, PNG, or JPEG).`);
    }

    if (added.length > 0) {
      setPendingList((prev) => [...prev, ...added].slice(0, 10));
      setPhase(errors.length > 0 ? { kind: "error", message: errors.join(" ") } : { kind: "ready" });
    } else if (errors.length > 0) {
      setPhase({ kind: "error", message: errors.join(" ") });
    } else {
      setPhase({ kind: "idle" });
    }
  }

  function removePending(id: string) {
    setPendingList((prev) => {
      const target = prev.find((p) => p.id === id);
      if (target?.previewUrl) URL.revokeObjectURL(target.previewUrl);
      const next = prev.filter((p) => p.id !== id);
      if (next.length === 0) setPhase({ kind: "idle" });
      return next;
    });
  }

  async function onSend() {
    if (pendingList.length === 0) return;
    setPhase({ kind: "sending" });
    let anyRedelivered = false;
    let firstErr: string | null = null;
    const remaining: Pending[] = [];

    for (const p of pendingList) {
      const item: QueuedCapture = {
        id: p.id,
        orgId: org.id,
        locationId: locationId || null,
        blob: p.blob,
        filename: p.filename,
        contentType: p.contentType,
        channel: p.channel,
        createdAt: Date.now(),
      };
      if (typeof navigator !== "undefined" && navigator.onLine === false) {
        await captureQueue.add(item);
        if (p.previewUrl) URL.revokeObjectURL(p.previewUrl);
        await refreshQueued();
        continue;
      }
      try {
        const res = await sendCapture(item);
        anyRedelivered = anyRedelivered || res.redelivered;
        if (p.previewUrl) URL.revokeObjectURL(p.previewUrl);
        setSubmitted((prev) => [
          {
            localId: p.id,
            filename: p.filename,
            sizeBytes: p.blob.size,
            runId: res.runId,
            runNumber: res.runNumber,
            redelivered: res.redelivered,
          },
          ...prev.filter((x) => x.localId !== p.id),
        ]);
      } catch (err) {
        if (err instanceof SendError && err.retryable && err.message === "You're offline.") {
          await captureQueue.add(item);
          if (p.previewUrl) URL.revokeObjectURL(p.previewUrl);
          await refreshQueued();
        } else {
          const msg = err instanceof Error ? err.message : "Sending failed.";
          firstErr = firstErr ?? `${p.filename}: ${msg}`;
          remaining.push(p);
          setSubmitted((prev) => [
            {
              localId: p.id,
              filename: p.filename,
              sizeBytes: p.blob.size,
              runId: null,
              runNumber: null,
              redelivered: false,
              error: msg,
            },
            ...prev.filter((x) => x.localId !== p.id),
          ]);
        }
      }
    }

    setPendingList(remaining);
    if (firstErr) setPhase({ kind: "error", message: firstErr });
    else if (typeof navigator !== "undefined" && navigator.onLine === false) setPhase({ kind: "queued" });
    else setPhase({ kind: "sent", redelivered: anyRedelivered });
  }

  function reset() {
    for (const p of pendingList) if (p.previewUrl) URL.revokeObjectURL(p.previewUrl);
    setPendingList([]);
    setPhase({ kind: "idle" });
  }

  const busy = phase.kind === "sending" || phase.kind === "preparing";
  const primaryLabel = desktop ? "Select invoices (PDF, PNG, JPEG)" : "Take photo";

  return (
    <div className={`${styles.body} ${desktop ? styles.desktop : ""}`}>
      <div className={styles.topRow}>
        <div>
          <h1 className={styles.title}>{desktop ? "Upload & extract invoices" : "Send an invoice"}</h1>
          <p className={styles.meta}>{org.name}</p>
        </div>
        {desktop ? (
          <Link className={styles.inkLink} href={`/o/${org.slug}/pipeline`}>
            Back to pipeline
          </Link>
        ) : null}
      </div>

      {!canUpload ? (
        <div className={styles.notice} role="note">
          <p className={styles.noticeTitle}>Read-only access</p>
          <p className={styles.noticeText}>
            The demo viewer can look around but can&apos;t send invoices. Sign in as Elena (AP manager) to try a real upload.
          </p>
          <a className={`btn btn-outline ${styles.tallLink}`} href="/login?next=%2Fcapture%3Fdesktop%3D1">
            Sign in as Elena
          </a>
        </div>
      ) : null}

      <div className={styles.field}>
        <label htmlFor="capture-location" className="field-label">
          Location
        </label>
        <select
          id="capture-location"
          className={`input ${styles.select}`}
          value={locationId}
          onChange={(e) => chooseLocation(e.target.value)}
          disabled={!canUpload}
        >
          <option value="">Choose a location</option>
          {locations.map((l) => (
            <option key={l.id} value={l.id}>
              {l.name}
            </option>
          ))}
        </select>
      </div>

      <input
        ref={cameraRef}
        className="sr-only"
        type="file"
        accept="image/*"
        capture="environment"
        tabIndex={-1}
        aria-hidden="true"
        onChange={(e) => {
          void onPickedFiles(e.target.files, true);
          e.target.value = "";
        }}
      />
      <input
        ref={fileRef}
        className="sr-only"
        type="file"
        multiple
        accept="image/png,image/jpeg,image/webp,application/pdf"
        tabIndex={-1}
        aria-hidden="true"
        onChange={(e) => {
          void onPickedFiles(e.target.files, false);
          e.target.value = "";
        }}
      />

      {pendingList.length === 1 ? (
        <figure className={styles.preview}>
          {pendingList[0]!.previewUrl ? (
            // eslint-disable-next-line @next/next/no-img-element -- local blob preview
            <img src={pendingList[0]!.previewUrl} alt="Preview of the invoice" className={styles.previewImg} />
          ) : (
            <div className={styles.pdf}>PDF</div>
          )}
          <figcaption className={styles.meta}>
            {pendingList[0]!.filename} · {formatSize(pendingList[0]!.blob.size)}
          </figcaption>
        </figure>
      ) : pendingList.length > 1 ? (
        <div className={styles.batchList} aria-label="Selected invoices">
          <div className={styles.meta}>{pendingList.length} files queued (max 10)</div>
          {pendingList.map((p) => (
            <div key={p.id} className={styles.batchRow}>
              <span className={styles.batchName}>
                {p.filename} <span className={styles.meta}>· {formatSize(p.blob.size)}</span>
              </span>
              <button type="button" className={styles.linkBtn} onClick={() => removePending(p.id)} disabled={busy}>
                Remove
              </button>
            </div>
          ))}
        </div>
      ) : null}

      <div className={styles.actions}>
        {pendingList.length > 0 ? (
          <>
            <Button variant="ink" block className={styles.big} onClick={onSend} loading={phase.kind === "sending"} disabled={!canUpload}>
              {pendingList.length > 1 ? `Upload & extract ${pendingList.length} invoices` : "Upload & extract"}
            </Button>
            <Button variant="outline" block className={styles.tall} onClick={() => fileRef.current?.click()} disabled={busy}>
              Add more files
            </Button>
            <Button variant="ghost" block className={styles.tall} onClick={reset} disabled={busy}>
              Clear selection
            </Button>
          </>
        ) : (
          <>
            <Button
              variant="ink"
              block
              className={styles.big}
              onClick={() => (desktop ? fileRef : cameraRef).current?.click()}
              disabled={!canUpload}
              loading={phase.kind === "preparing"}
            >
              {primaryLabel}
            </Button>
            {!desktop ? (
              <Button variant="outline" block className={styles.tall} onClick={() => fileRef.current?.click()} disabled={!canUpload}>
                Choose photos or PDFs
              </Button>
            ) : null}
          </>
        )}
      </div>

      <div className={styles.status} role="status" aria-live="polite">
        {phase.kind === "sent" ? (
          <p className={styles.ok}>
            {phase.redelivered ? "Already received · duplicate file deduplicated." : "Uploaded · live extraction running below."}
          </p>
        ) : null}
        {phase.kind === "queued" ? <p className={styles.ok}>Saved offline · will upload when connected.</p> : null}
        {phase.kind === "error" ? <p className={styles.error}>{phase.message}</p> : null}
        {queued > 0 ? (
          <p className={styles.meta}>
            {queued} waiting to send ·{" "}
            <button type="button" className={styles.linkBtn} onClick={() => void flushQueue()}>
              Retry now
            </button>
          </p>
        ) : null}
      </div>

      {submitted.length > 0 ? (
        <section className={styles.results} aria-label="Extraction progress and results">
          <h2 className={styles.resultsTitle}>Extraction runs</h2>
          {submitted.map((item) => {
            const run = item.runId ? runMap[item.runId] : undefined;
            const inv = run?.invoice;
            const extDetail = run?.extraction_detail;
            const warnings = extDetail?.warnings ?? [];
            const vendorLabel = inv?.matched_vendor ?? inv?.extracted_vendor ?? "—";
            return (
              <div key={item.localId} className={styles.resultCard}>
                <div className={styles.resultHead}>
                  <strong>{item.filename}</strong>
                  <span className={styles.resultBadge}>
                    {item.error
                      ? "Rejected"
                      : item.redelivered && !run
                        ? "Deduplicated (SHA-256)"
                        : run
                          ? formatRunStatus(run)
                          : "Starting…"}
                  </span>
                </div>
                {item.error ? <p className={styles.meta}>{item.error}</p> : null}
                {run?.last_event_summary ? <p className={styles.meta}>{run.last_event_summary}</p> : null}
                {inv ? (
                  <div className={styles.resultMeta}>
                    <span>Vendor: {vendorLabel}</span>
                    <span>Invoice: {inv.invoice_number ?? "—"}</span>
                    <span>
                      Total: {inv.total != null ? `${inv.currency ?? "USD"} ${inv.total}` : "—"}
                    </span>
                    <span>Lines: {inv.line_count}</span>
                    <span>
                      Conf: {inv.doc_confidence != null ? `${Math.round(Number(inv.doc_confidence) * 100)}%` : "—"}
                    </span>
                    <span>
                      Engine: {extDetail?.model ?? extDetail?.parser_source ?? inv.extraction_mode ?? "live"}
                    </span>
                  </div>
                ) : null}
                {warnings.length > 0 ? (
                  <p className={styles.warningText}>Security / document warnings: {warnings.join(", ")}</p>
                ) : null}
                {inv?.invoice_id ? (
                  <div className={styles.resultLinks}>
                    {run?.current_stage === "review" || inv.status === "in_review" ? (
                      <Link className={styles.inkLink} href={`/o/${org.slug}/extraction/${inv.invoice_id}`}>
                        Open in Extraction review →
                      </Link>
                    ) : (
                      <Link className={styles.inkLink} href={`/o/${org.slug}/invoices/${inv.invoice_id}`}>
                        Open invoice detail →
                      </Link>
                    )}
                    <Link className={styles.inkLink} href={`/o/${org.slug}/pipeline`}>
                      Pipeline
                    </Link>
                  </div>
                ) : null}
              </div>
            );
          })}
        </section>
      ) : null}

      <p className={styles.meta}>
        Accepts single or multiple PDFs (up to 10 pages, 10 MB), PNG, and JPEG.{" "}
        <a className={styles.inkLink} href={desktop ? "/capture" : "/capture?desktop=1"}>
          {desktop ? "Phone camera view" : "Desktop upload"}
        </a>
      </p>
    </div>
  );
}
