const path = require("node:path");
const { expect, test } = require("@playwright/test");
const { demo, button, tab, role, json, dictionaryTest, verifyJsonPreview } = require("./helpers.cjs");

demo();

test("chat keeps the conversation across tabs and offers suggestions and a fresh chat", async ({ page }) => {
  const growth = "Why did operating expenses grow faster than revenue in the last 12 months?";
  const restatement = "What would the 2024 P&L look like under today's mapping rules?";
  await page.goto("/#chat");
  await button(page, growth).click();
  await expect(page.locator(".msg.assistant")).toContainText("16.04");
  await tab(page, "Chat");
  await tab(page, "Data quality");
  await tab(page, "Chat");
  await expect(page.locator(".msg.user")).toContainText(growth);
  const suggestions = button(page, "Suggested questions");
  await suggestions.click();
  await expect(suggestions).toHaveAttribute("aria-expanded", "true");
  await button(page, restatement).click();
  await expect(page.locator(".msg.assistant").last()).toContainText("4,693,312.92");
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
  await dictionaryTest(page, "gold.dim_branch");
});

test("suggesting a mapping does not change it; Analyst can approve and restore", async ({ page }) => {
  await page.goto("/#quality");
  const baseline = (await json(page, "/api/quality")).expense_reconciliation[0].local_mapping_version;
  const row = page.getByRole("row").filter({ hasText: "6455 IT Consulting" }).first();
  await button(row, "Suggest mapping with AI").click();
  await expect(row).toContainText("86% confidence (Dataset fallback)");
  await expect(button(row, "Approve 6455 → 6110 and rerun")).toBeDisabled();
  expect((await json(page, "/api/quality")).expense_reconciliation[0].local_mapping_version).toBe(baseline);
  await role(page, "analyst");
  await button(row, "Approve 6455 → 6110 and rerun").click();
  await expect(page.getByText(/60 local account records remain in suspense/)).toBeVisible({ timeout: 90000 });
  expect((await json(page, "/api/quality")).expense_reconciliation[0].local_mapping_version).not.toBe(baseline);
  await button(page, "Restore baseline mapping").click();
  await expect(page.getByText(/120 local account records remain in suspense/)).toBeVisible({ timeout: 90000 });
  expect((await json(page, "/api/quality")).expense_reconciliation[0].local_mapping_version).toBe(baseline);
});

test("payroll break resolve and reopen retain the variance", async ({ page }) => {
  await page.goto("/#quality");
  await role(page, "analyst");
  const payroll = page.locator("form").filter({ has: page.getByRole("heading", { name: "Review payroll reconciliation" }) });
  await payroll.getByLabel("Payroll break").selectOption("BR183 2026-09");
  await payroll.getByLabel("Resolution reason").fill("Timing difference checked.");
  await button(payroll, "Mark resolved").click();
  await expect(payroll).toContainText("7 breaks awaiting review.");
  await expect(payroll).toContainText("Variance $2,395.05");
  await expect(payroll).toContainText("Timing difference checked.");
  await button(payroll, "Reopen break").click();
  await expect(payroll).toContainText("8 breaks awaiting review.");
  await expect(payroll).toContainText("Variance $2,395.05");
});

test("late trial-balance upload replaces the estimate and reset restores it", async ({ page }) => {
  await page.goto("/#quality");
  await role(page, "analyst");
  const tb = page.locator("form").filter({ has: page.getByRole("heading", { name: "November 2026 trial-balance delivery" }) });
  const late = async () => (await json(page, "/api/quality")).expense_exceptions.find(row => row.issue === "Trial balance not received").records;
  expect(await late()).toBe(3);
  await tb.getByLabel("Trial-balance CSV").setInputFiles(path.join(__dirname, "../data/expense/samples/br039_nov_2026_trial_balance.csv"));
  await button(tb, "Upload trial balance and rerun").click();
  await expect(tb.getByRole("status")).toContainText("the branch estimate was replaced", { timeout: 90000 });
  expect(await late()).toBe(2);
  await button(tb, "Reset trial-balance upload").click();
  await expect(tb.getByRole("status")).toContainText("Baseline estimate restored", { timeout: 90000 });
  expect(await late()).toBe(3);
  expect((await json(page, "/api/quality")).expense_reconciliation.every(row => row.passed)).toBe(true);
});
