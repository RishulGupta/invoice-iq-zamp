# Deploy InvoiceIQ on Vercel

One Vercel project builds the Next.js web service and the private FastAPI core from the repository root. The web service uses the internal `INVOICEIQ_CORE_URL` binding from `vercel.json`. Supabase hosts Postgres, Auth, and the private `documents` bucket.

## 1. Push a clean source snapshot

The original checkout contains older commits with credential material. From the InvoiceIQ folder in PowerShell, export the current source to a new folder and initialize a fresh Git repository there. Create an empty GitHub repository before running the push.

```powershell
& .\tools\export-vercel-source.ps1 -Destination ..\invoiceiq-vercel
Set-Location ..\invoiceiq-vercel
git init -b main
git add --all
git diff --cached --stat
git commit -m "Prepare InvoiceIQ for Vercel"
git remote add origin https://github.com/YOUR_USERNAME/YOUR_REPO.git
git push -u origin main
```

Rotate any database password, Supabase secret key, and access token previously shared. Update your local configuration after rotating them.

## 2. Import the GitHub repository

In [Vercel New Project](https://vercel.com/new), import the repository once. Keep the Root Directory at the repository root (`./`). Leave framework, build, install, output and start overrides unset. The root config runs `pnpm build` from `apps/web` and builds FastAPI using `services/core/Dockerfile.vercel`. The Dockerfile includes the native OCR libraries and selects request-driven execution.

## 3. Enter the Production environment variables

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | Supabase **Connect → Direct → Session pooler** connection URI, typically port 5432. Replace the password placeholder with the URL-encoded database password and use `?sslmode=require` if the URI has no query string. |
| `SUPABASE_URL` | Supabase Project URL |
| `SUPABASE_SERVICE_ROLE_KEY` | New Supabase secret API key, or legacy service-role key |
| `NEXT_PUBLIC_SUPABASE_URL` | Same Project URL |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Supabase publishable key, or legacy anon key |
| `CORE_HMAC_SECRET` | New random secret of at least 32 characters, shared by both services through this project setting |
| `ENABLE_PUBLIC_DEMO` | `true` |
| `PORT` | `8080` for Vercel to reach the FastAPI container |
| `LLM_MODE` | `fixture` for the no-paid-API demo. The packaged PDFs use the actual local parser and database pipeline. |

For a random HMAC secret, run `node -e "console.log(require('node:crypto').randomBytes(32).toString('hex'))"` in PowerShell and paste the output only into Vercel. The dashboard project variables apply to both services. If analysts sign in and your Supabase project uses legacy symmetric Auth signing, also set `SUPABASE_JWT_SECRET` to that project's JWT secret.

Use the existing seeded demo database if available. For a new Supabase project, apply the migrations to the empty database and run `uv run python -m app.demo.seed --masters-only --today 2026-11-29` from `services/core` with its server-side environment pointing to that database. That date matches the bundled sample invoices. If the schema exists and migration history is empty, compare the schema and migration files before reconciling history. Reapplying the first migration will collide with existing objects.

## 4. Deploy and verify

1. Click **Deploy**. Confirm the build log shows the `web` and `core` services.
2. Open the production URL in a private browser window. Confirm the homepage and `/api/runs` both load.
3. Process **Matched invoice**. Check the extracted fields, PO match and sandbox bill. Process it again and check that the duplicate links to the original run.
4. Process **Price variance** and **Missing invoice number**. Check the hold and review outcomes, respectively. Refresh the page and confirm run history persists.

Vercel executes one pipeline step per polling request for the selected run. Reopen a running item from history to continue it after closing the page. The hosted demo supports files up to 4 MB. The standalone scheduler, MCP HTTP endpoint and background resolution drafts run in the local core service.
