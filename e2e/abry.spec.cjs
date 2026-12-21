const path = require("node:path");
const { expect, test } = require("@playwright/test");
const { demo, button, tab, role, json, dictionaryTest, verifyJsonPreview } = require("./helpers.cjs");

demo();

test("chat keeps the conversation across tabs and offers suggestions and a fresh chat", async ({ page }) => {
  const growth = "What was the operating expense mix in the last 12 months?";
  const restatement = "How would McAllister's SAL2 producer draws look under current rules?";
  await page.goto("/#chat");
  await button(page, growth).click();
  await expect(page.locator(".msg.assistant")).toContainText("611,453,393.81");
  await tab(page, "Chat");
  await tab(page, "Data quality");
  await tab(page, "Chat");
  await expect(page.locator(".msg.user")).toContainText(growth);
  const suggestions = button(page, "Suggested questions");
  await suggestions.click();
  await expect(suggestions).toHaveAttribute("aria-expanded", "true");
  await button(page, restatement).click();
  await expect(page.locator(".msg.assistant").last()).toContainText("453,475.00");
  await expect(page.locator(".msg.user")).toHaveCount(2);
  await expect(suggestions).toHaveAttribute("aria-expanded", "false");
  await page.getByLabel("Message").fill("Draft to clear");
  await button(page, "New chat").click();
  await expect(page.getByRole("heading", { name: "Ask your data lake" })).toBeVisible();
  await expect(button(page, growth)).toBeVisible();
  await expect(page.getByLabel("Message")).toBeEmpty();
  await expect(page.locator(".msg")).toHaveCount(0);
});

test("tool output formats truncated Unicode JSON and scrolls on both axes", async ({ page }) => {
  await verifyJsonPreview(page);
});

test("dictionary previews a Gold table, shows an inline SQL error, and drafts chat", async ({ page }) => {
  await dictionaryTest(page, "gold.dim_agency");
});

test("LLM badge reflects fallback and recovery without calling Claude", async ({ page }) => {
  const question = "What was the operating expense mix in the last 12 months?";
  let llmStatus = "unavailable";
  await page.route("**/api/health", route => route.fulfill({ json: {
    status: "ok", model: "claude-sonnet-5-5", llm_status: "unchecked", roles: ["reader", "analyst"],
  } }));
  await page.route("**/api/chat", route => route.fulfill({ json: {
    reply: "Demo fixture", steps: [], llm_status: llmStatus,
  } }));
  await page.goto("/#chat");
  await expect(page.getByText("LLM: not yet checked", { exact: true })).toBeVisible();
  await button(page, question).click();
  await expect(page.getByText("LLM: unavailable — demo mode", { exact: true })).toBeVisible();
  llmStatus = "available";
  await page.getByLabel("Message").fill(question);
  await button(page, "Send").click();
  await expect(page.getByText("LLM: claude-sonnet-5-5", { exact: true })).toBeVisible();
});

test("suggesting a mapping does not change it; Analyst can approve and restore", async ({ page }) => {
  await page.goto("/#quality");
  const baseline = (await json(page, "/api/quality")).abry_reconciliation[0].mapping_version;
  const row = page.getByRole("row").filter({ hasText: "AG055 RETRO" });
  await button(row, "Suggest mapping with AI").click();
  await expect(row).toContainText("86% confidence (Dataset fallback)");
  await expect(button(row, "Approve RETRO → 5100 and rerun")).toBeDisabled();
  expect((await json(page, "/api/quality")).abry_reconciliation[0].mapping_version).toBe(baseline);
  await role(page, "analyst");
  await page.getByLabel("Approver name").fill("Demo Mapping Reviewer");
  await button(row, "Approve RETRO → 5100 and rerun").click();
  await expect(page.getByText(/5 Paycor earnings-code items await review/)).toBeVisible({ timeout: 90000 });
  expect((await json(page, "/api/quality")).abry_reconciliation[0].mapping_version).not.toBe(baseline);
  await page.getByText("Mapping approval audit", { exact: true }).click();
  await expect(page.getByText(/Demo Mapping Reviewer · Analyst/)).toBeVisible();
  await button(page, "Restore baseline mapping").click();
  await expect(page.getByText(/6 Paycor earnings-code items await review/)).toBeVisible({ timeout: 90000 });
  expect((await json(page, "/api/quality")).abry_reconciliation[0].mapping_version).toBe(baseline);
});

test("monthly close, commentary approval and history download", async ({ page }) => {
  await page.goto("/#quality");
  await expect(page.getByText("98.6% automatic")).toBeVisible();
  await expect(page.getByText("58.99% detail", { exact: true })).toBeVisible();
  await expect(page.getByText(/41\.01% trial-balance-only/)).toBeVisible();
  await expect(page.getByText("92.92% detail", { exact: true })).toBeVisible();
  await expect(page.getByText(/total expense unchanged/)).toBeVisible();
  await expect(page.getByRole("cell", { name: "Pro forma", exact: true })).toBeVisible();
  await expect(button(page, "Download mapping history ZIP")).toBeDisabled();
  await role(page, "analyst");
  await page.getByLabel("Approver name").fill("Demo Close Reviewer");
  await button(page, "Draft commentary with AI").click();
  await expect(page.getByText("First draft · Ledger fallback")).toBeVisible();
  await page.getByLabel("Commentary draft").fill("Checked the signed expense and budget.");
  await button(page, "Approve commentary").click();
  await expect(page.getByText("Approved:", { exact: true })).toBeVisible();
  await page.getByText("Commentary audit", { exact: true }).click();
  await expect(page.getByText(/Demo Close Reviewer · Analyst/)).toBeVisible();
  await button(page, "Reset commentary").click();
  await expect(page.getByText("Approved:", { exact: true })).toHaveCount(0);
  const download = page.waitForEvent("download");
  await button(page, "Download mapping history ZIP").click();
  expect((await download).suggestedFilename()).toBe("highstreet-mapping-history.zip");
});

test("retired department proposals can be approved and restored", async ({ page }) => {
  await page.goto("/#quality");
  await role(page, "analyst");
  const proposal = page.getByLabel("Department proposal");
  const selected = await proposal.inputValue();
  await button(page, "Approve department routing and rerun").click();
  await expect(button(page, "Restore baseline departments")).toBeVisible({ timeout: 90000 });
  await expect(proposal).not.toHaveValue(selected);
  await button(page, "Restore baseline departments").click();
  await expect(button(page, "Restore baseline departments")).toHaveCount(0, { timeout: 90000 });
  await expect(proposal).toHaveValue(selected);
});

test("heat-map resolve and reopen retain the variance", async ({ page }) => {
  await page.goto("/#quality");
  await role(page, "analyst");
  const payroll = page.locator("form").filter({ has: page.getByRole("heading", { name: "Review November OpEx heat-map flags" }) });
  await payroll.getByLabel("Heat-map flag").selectOption("AG206 6900");
  await payroll.getByLabel("Resolution reason").fill("Timing difference checked.");
  await button(payroll, "Mark resolved").click();
  await expect(payroll).toContainText("40 flags awaiting review.");
  await expect(payroll).toContainText("Variance -$82,116.02");
  await expect(payroll).toContainText("Timing difference checked.");
  await button(payroll, "Reopen flag").click();
  await expect(payroll).toContainText("41 flags awaiting review.");
  await expect(payroll).toContainText("Variance -$82,116.02");
});

test("uploading and resetting Kendrick's crosswalk changes apparent hires", async ({ page }) => {
  await page.goto("/#quality");
  await role(page, "analyst");
  const crosswalk = page.locator("form").filter({ has: page.getByRole("heading", { name: "Kendrick employee ID crosswalk" }) });
  await expect(crosswalk).toContainText("Hires: $1,583,189.09");
  await crosswalk.getByLabel("Employee crosswalk CSV").setInputFiles(path.join(__dirname, "../data/abry/samples/kendrick_employee_crosswalk.csv"));
  await button(crosswalk, "Upload crosswalk and rerun").click();
  await expect(crosswalk.getByRole("status")).toContainText("Kendrick identity links applied", { timeout: 90000 });
  await expect(crosswalk).toContainText("Hires: $182,761.86");
  await button(crosswalk, "Reset crosswalk upload").click();
  await expect(crosswalk.getByRole("status")).toContainText("Baseline crosswalk restored", { timeout: 90000 });
  await expect(crosswalk).not.toContainText("Hires: $182,761.86");
  expect((await json(page, "/api/quality")).abry_reconciliation.every(row => row.passed)).toBe(true);
});
