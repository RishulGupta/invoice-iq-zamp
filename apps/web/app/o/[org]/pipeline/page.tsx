import { notFound } from "next/navigation";
import { Screen } from "@/components/shell";
import { EmptyState } from "@/components/ui";
import { RecentRunsTable } from "@/components/pipeline/RecentRunsTable";
import { RunInspector } from "@/components/pipeline/RunInspector";
import { ReviewerGuideBanner } from "@/components/pipeline/ReviewerGuideBanner";
import styles from "@/components/pipeline/pipeline.module.css";
import { count, time } from "@/lib/format";
import { RealtimeRefresh } from "@/lib/realtime";
import { getPipelineData } from "@/lib/queries/pipeline";
import { getSessionContext } from "@/lib/supabase/session";
import { createClient } from "@/lib/supabase/server";

export const dynamic = "force-dynamic";
export const metadata = { title: "Pipeline · Ledgic" };

export default async function PipelinePage({
  params,
  searchParams,
}: {
  params: Promise<{ org: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const [{ org: orgSlug }, sp] = await Promise.all([params, searchParams]);
  const session = await getSessionContext(orgSlug);
  if (session.status !== "ok") notFound();
  const { org } = session.context;
  const tz = org.timezone;
  const runParam = Array.isArray(sp.run) ? sp.run[0] : sp.run;

  const supabase = await createClient();
  const data = await getPipelineData(supabase, org.id, runParam);
  const { today, status } = data;
  const received = today?.received ?? 0;
  const runsToday = status?.runs_today ?? received;
  const lastRun = status?.last_run_at ? time(status.last_run_at, tz) : null;
  const paused = status?.pipeline_paused_reason ?? null;

  const statusItems = [
    lastRun ? `Last run ${lastRun}` : "No runs yet",
    `${count(runsToday)} runs today`,
    { text: `Dead-letter queue ${count(status?.dead_letters_open ?? 0)}`, risk: (status?.dead_letters_open ?? 0) > 0 },
  ];

  return (
    <Screen
      title="InvoiceIQ"
      context="autonomous-ap-analyst"
      status={paused ? undefined : { text: "Active · Autonomous Pipeline" }}
      degraded={paused}
      statusItems={statusItems}
      version={status?.workflow_version ?? undefined}
    >
      <RealtimeRefresh tables={["pipeline_events"]} orgId={org.id} />

      <ReviewerGuideBanner orgSlug={org.slug} />

      <div className={styles.body}>
        <div className={styles.left}>
          <section className={styles.runs} aria-labelledby="runs-title" style={{ padding: "0 20px 20px 20px" }}>
            <div className={styles.runsHead} style={{ marginBottom: "14px" }}>
              <div>
                <h2 id="runs-title" className="section-label" style={{ fontSize: "16px", fontWeight: 700 }}>
                  Live Invoices & Decisions
                </h2>
                <span className="meta" style={{ fontSize: "12px", color: "var(--color-ink-muted)" }}>
                  Click any invoice below to inspect its extraction, PO match, and decision explanation.
                </span>
              </div>
            </div>
            {data.recent.length ? (
              <RecentRunsTable rows={data.recent} selectedRunId={data.selected?.run.run_id ?? null} timeZone={tz} />
            ) : (
              <EmptyState title="No runs yet">Runs appear here as soon as a document is received.</EmptyState>
            )}
          </section>
        </div>
        <RunInspector
          selected={data.selected}
          routedToPeople={today?.routed_to_people ?? 0}
          orgSlug={org.slug}
          timeZone={tz}
        />
      </div>
    </Screen>
  );
}
