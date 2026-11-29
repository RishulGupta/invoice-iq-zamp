# AGENTS.md — InvoiceIQ Engineering & Governance Rules

InvoiceIQ is an autonomous AI accounts payable analyst built for Zamp's AI Solutions Analyst PS-1 case study, founded on [Ledgic](https://github.com/alihdrndm/ledgic) (MIT) inside this local workspace.

## Mandatory Permanent Instructions

1. **Read project documentation before every stage.**
   Before planning or implementing any change, read `docs/MASTER_PLAN.md`, `docs/ARCHITECTURE.md`, `docs/REQUIREMENTS_TRACEABILITY.md`, `docs/PROGRESS.md`, `docs/KNOWN_LIMITATIONS.md`, and `docs/ASSUMPTIONS.md`.
2. **Implement features rather than only describing them.**
   Execute real code, database migrations, configuration, and tests directly in the workspace.
3. **Prefer existing working modules over unnecessary rewrites.**
   Keep Ledgic's architecture (`apps/web`, `services/core`, `supabase`, `contracts`) unless a verified technical limitation requires a change. Port or adapt selective, verified modules per `docs/REPOSITORY_INTEGRATION_MAP.md` instead of rewriting working subsystems or blindly merging reference apps.
4. **Never fabricate test results or replace actual execution with fake UI animations.**
   Report only test counts, command outputs, and browser checks directly observed after the final edit. Every dashboard figure, extraction result, match verdict, and audit entry must come from real database queries and pipeline runs.
5. **Never weaken financial controls to make tests pass.**
   Preserve all Postgres RLS policies, `security definer` RPC role limits ($5,000 AP manager limit, controller-only fraud release), segregation-of-duties rules, confidence gates (0.90 doc / 0.75 field floor), tolerance thresholds (±2% or $25), money-figure guards, and append-only SHA-256 hash-chained audit logs.
6. **Never expose credentials or commit secrets.**
   Keep `.env`, `apps/web/.env.local`, API keys, and tokens out of Git and documentation. Use isolated local development credentials and synthetic data only.
7. **Keep AI extraction separate from deterministic financial decisions.**
   AI models/OCR extract structured document fields, retrieve contract clauses, and draft prose; deterministic Python (`services/core/app/domain/`) and PostgreSQL RPCs (`supabase/migrations/`) decide eligibility, tolerances, risk holds, pay/hold amounts, approvals, and ERP postings.
8. **Use exact decimal arithmetic for money.**
   Use Python `decimal.Decimal` (backend) and `decimal.js` / PostgreSQL `numeric` (frontend/DB) for all currency, quantity, rate, tax, freight, and tolerance calculations. Never use IEEE-754 floats for monetary math.
9. **Record assumptions and actual limitations.**
   Update `docs/ASSUMPTIONS.md` and `docs/KNOWN_LIMITATIONS.md` whenever scope, constraints, mock adapters, or environment limitations change.
10. **Preserve upstream attribution.**
    Maintain all upstream `LICENSE` files, copyright headers, and attribution records in `THIRD_PARTY_NOTICES.md`. Do not copy code from repositories with missing or unclear licenses (e.g., `SmartAP` lacks a root `LICENSE` file).
11. **Update documentation and tests after every stage.**
    Update `docs/PROGRESS.md`, `docs/REQUIREMENTS_TRACEABILITY.md`, `docs/KNOWN_LIMITATIONS.md`, and automated tests at the end of every stage.
12. **Execute relevant unit, integration and browser tests.**
    Run `services/core` pytest (unit + integration), `supabase test db` (pgTAP), `apps/web` typecheck/lint/tokens/E2E, and real browser verification before marking a stage complete.
13. **Keep the working application functional after every stage.**
    Ensure local Supabase, FastAPI core (`:8000`), and Next.js web (`:3000`) boot cleanly and serve end-to-end flows after every stage.
14. **Create a local Git checkpoint for each completed stage.**
    Stage and commit completed stage artifacts locally with a clear stage checkpoint commit message (never committing `.env*`, `_reference_repos/`, or secrets).
15. **Never push, deploy, spend money or modify external accounts without appropriate authorization.**
    Default to `LLM_MODE=fixture` locally ($0 cost). Never run `git push`, cloud deploys, paid API calls, or external ERP/email mutations without explicit user approval.

## Workspace Boundaries & Environment Conventions

- **Independent tools only:** Do **not** integrate Zamp or Pace APIs/SDKs.
- **Reference repositories (`_reference_repos/`):** Git-ignored, outside the application runtime, and strictly read-only for architectural comparison and selective module adaptation.
- **Windows local runtime note:** `uvicorn >= 0.54` defaults to `ProactorEventLoop` on Windows, which is incompatible with `psycopg` async pools; start `services/core` via an explicit `asyncio.SelectorEventLoop` factory (documented in `README.md` / `docs/KNOWN_LIMITATIONS.md`).
