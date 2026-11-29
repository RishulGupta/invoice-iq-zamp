# InvoiceIQ

InvoiceIQ is a one-page accounts payable demo for the Zamp AI Solutions Analyst PS-1 case study. Upload an invoice to see what was extracted, how it matched procurement records, and whether it was posted to the sandbox or held for review.

For a single Vercel project with both Next.js and FastAPI, see [DEPLOYMENT.md](DEPLOYMENT.md).

## Run the demo

Use a dedicated Supabase project with synthetic data. For hosted Supabase, set a fresh access token in your terminal, link your project and apply migrations using the Supabase CLI:

```sh
supabase link --project-ref <project-ref>
supabase db push --dry-run
supabase db push
supabase migration list
```

For local Supabase, run `supabase start` from the repo root and use the credentials it prints.

1. Copy `.env.example` to `.env` and `apps/web/.env.local`. Set `DATABASE_URL` in the root file using the Direct or Session pooler string from Supabase Connect. Percent-encode any reserved characters in the password. Set `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` in the root file. The web demo uses `CORE_URL`, `ENABLE_PUBLIC_DEMO=true`, and the same `CORE_HMAC_SECRET` as Core. Use a random secret of at least 32 characters with hosted Supabase.
2. From `services/core`, run `uv sync`, then `uv run python -m app.demo.seed --masters-only --today YYYY-MM-DD`. Use the same day when generating sample invoices. This seeds synthetic vendors, POs, GRNs, and policies without adding invoice runs.
3. From `services/core`, run `uv run python run.py` and check [Core health](http://127.0.0.1:8002/health). Set `CORE_URL=http://127.0.0.1:8002` in `apps/web/.env.local`. From the repo root, run `pnpm install` and `pnpm dev`. Open [InvoiceIQ](http://localhost:3000).
4. From the repo root, run `uv run --project services/core python tools/corpus/mvp_samples.py --day YYYY-MM-DD`. Upload the generated files from `tools/corpus/out/mvp`.

| Input | Expected behavior |
|---|---|
| `01-matched.pdf` | Vendor, PO and receipt agree. The worker can post to the sandbox ERP. |
| Upload the same file again | A SHA-256 duplicate is recorded without a second run. |
| `02-price-variance.pdf` | Invoiced shrimp costs $4.12/lb against $3.68/lb on the PO. The worker should flag the $88.00 variance for review. |
| `03-missing-number.pdf` | The missing invoice number should park the run at extraction review. |

The public page accepts synthetic invoices and shares their run history. The authenticated workspace handles clerical corrections and role-based decisions. `LLM_MODE=fixture` uses real local PDF/OCR extraction for uploaded documents at zero API cost. The ERP adapter is a sandbox.

## Verification

Run `pnpm typecheck`, `pnpm lint`, `pnpm --filter invoice-uploader-rishul check:tokens` and `pnpm build` from the root. Run `uv run pytest` and `uv run pytest -m integration` from `services/core`. The integration suite mutates its seeded test data and should use a disposable local Supabase stack. Run `supabase test db` against the local stack and `pnpm test:e2e demo.spec.ts --no-deps` for the public page in a browser after building the app.

For the submission rehearsal, run the web app, Core, and the seeded database together. After generating the three PDFs, set `E2E_LIVE_DEMO=true` and `E2E_BASE_URL` to your running web URL. From the repo root, run `pnpm test:e2e demo.spec.ts --no-deps --project=desktop-1280 --workers=1`. The live test uploads the PDFs and checks the persisted posting, duplicate, and review outcomes. Record the walkthrough using [the five-minute run sheet](docs/VIDEO_SCRIPT.md).

InvoiceIQ builds on [Ledgic](https://github.com/alihdrndm/ledgic). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for attribution.
