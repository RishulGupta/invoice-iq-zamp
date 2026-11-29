import { expect, test } from "@playwright/test";
import { resolve } from "node:path";

test("home opens without a sign-in and validates a selected file", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Invoice review" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Run history" })).toBeVisible();

  const process = page.getByRole("button", { name: "Process invoice" });
  await expect(process).toBeDisabled();
  await page.getByLabel("Invoice file").setInputFiles({
    name: "empty.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.alloc(0),
  });
  await process.click();
  await expect(page.getByText("Choose a PDF, JPG, PNG or WebP file between 1 byte and 4 MB.")).toBeVisible();

  for (const oldSample of ["Matched invoice", "Price variance", "Missing invoice number"]) {
    await expect(page.getByRole("button", { name: oldSample, exact: true })).toHaveCount(0);
  }
  await page.getByRole("button", { name: "Unknown PO reference", exact: true }).click();
  await expect(page.getByText("08-unknown-po-reference.pdf", { exact: true })).toBeVisible();
  await expect(process).toBeEnabled();
});

test("procurement and missing-date samples load as actual PDFs", async ({ page, request }) => {
  await page.goto("/");
  const samples = [
    ["Unknown PO reference", "08-unknown-po-reference.pdf"],
    ["PO number omitted", "09-po-number-omitted.pdf"],
    ["Missing invoice date", "10-missing-invoice-date.pdf"],
  ] as const;

  for (const [name, filename] of samples) {
    const response = await request.get("/samples/" + filename);
    expect(response.ok()).toBe(true);
    expect((await response.body()).subarray(0, 5).toString()).toBe("%PDF-");
    await page.getByRole("button", { name, exact: true }).click();
    await expect(page.getByText(filename, { exact: true })).toBeVisible();
  }
});

test("live PS-1 demo produces the four expected outcomes", async ({ page, request }) => {
  test.skip(process.env.E2E_LIVE_DEMO !== "true", "Requires a running, seeded Supabase and Core");
  test.setTimeout(180_000);
  const samples = resolve("../../tools/corpus/out/mvp");
  await page.goto("/");

  async function upload(filename: string) {
    await page.getByLabel("Invoice file").setInputFiles(resolve(samples, filename));
    const result = page.waitForResponse((response) =>
      response.url().includes("/api/demo/upload?") && response.request().method() === "POST",
    );
    await page.getByRole("button", { name: "Process invoice" }).click();
    const response = await result;
    expect(response.status(), await response.text()).toBe(201);
    return await response.json() as { run_id: string; run_number: number; redelivered: boolean };
  }

  const matched = await upload("01-matched.pdf");
  const matchedRun = page.getByRole("region", { name: `Run #${matched.run_number}`, exact: true });
  await expect(matchedRun.getByText("Posted to sandbox", { exact: true })).toBeVisible({ timeout: 45_000 });
  await expect(matchedRun.getByText("Sandbox bill", { exact: true })).toBeVisible();
  await expect(matchedRun.getByText("PO-BS-2041", { exact: true }).first()).toBeVisible();
  await expect(matchedRun.getByRole("list", { name: "Processing stages" }).getByRole("listitem")).toHaveCount(5);

  const duplicate = await upload("01-matched.pdf");
  expect(duplicate.redelivered).toBe(true);
  expect(duplicate.run_id).toBe(matched.run_id);
  await expect(page.getByText(/Duplicate upload/)).toBeVisible();

  const variance = await upload("02-price-variance.pdf");
  const varianceRun = page.getByRole("region", { name: `Run #${variance.run_number}`, exact: true });
  await expect(varianceRun.getByText("Recommended hold", { exact: true })).toBeVisible({ timeout: 45_000 });
  await expect(varianceRun.getByText("USD 88.00", { exact: true })).toBeVisible();
  const varianceRecord = await (await request.get(`/api/runs/${variance.run_id}`)).json();
  expect(varianceRecord.run).toMatchObject({ status: "waiting", exception_type: "price_variance", bill_id: null });

  const missing = await upload("03-missing-number.pdf");
  const missingRun = page.getByRole("region", { name: `Run #${missing.run_number}`, exact: true });
  await expect(missingRun.getByText("Needs review", { exact: true })).toBeVisible({ timeout: 45_000 });
  const missingRecord = await (await request.get(`/api/runs/${missing.run_id}`)).json();
  expect(missingRecord.run).toMatchObject({ status: "waiting", exception_type: "extraction_review", bill_id: null });

  await page.reload();
  const history = page.getByRole("region", { name: "Run history" });
  await expect(history.getByRole("button", { name: /01-matched.pdf/ })).toHaveCount(1);
  await expect(history.getByRole("button", { name: /02-price-variance.pdf/ })).toBeVisible();
  await expect(history.getByRole("button", { name: /03-missing-number.pdf/ })).toBeVisible();
  await history.getByRole("button", { name: "Posted", exact: true }).click();
  await expect(history.getByRole("button", { name: /01-matched.pdf/ })).toBeVisible();
  await expect(history.getByRole("button", { name: /02-price-variance.pdf/ })).toHaveCount(0);
  await history.getByRole("button", { name: "Needs review", exact: true }).click();
  await expect(history.getByRole("button", { name: /02-price-variance.pdf/ })).toBeVisible();
  await history.getByRole("searchbox", { name: "Search run history" }).fill("02-price-variance");
  await expect(history.getByRole("button", { name: /02-price-variance.pdf/ })).toBeVisible();
  await expect(history.getByRole("button", { name: /03-missing-number.pdf/ })).toHaveCount(0);
});
