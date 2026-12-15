const path = require("node:path");
const { expect, test } = require("@playwright/test");
const { demo, button, role, json, dictionaryTest, verifyJsonPreview } = require("./helpers.cjs");

demo();

test("tool output formats truncated Unicode JSON and scrolls on both axes", async ({ page }) => {
  await verifyJsonPreview(page);
});

test("dictionary masks Reader preview, shows an inline SQL error, and drafts chat", async ({ page }) => {
  await dictionaryTest(page, "gold.dim_agency", async results => {
    const president = results.getByRole("columnheader", { name: "agency_president", exact: true });
    const col = await president.evaluate(el => el.cellIndex);
    const names = results.locator("tbody tr").locator("td:nth-child(" + (col + 1) + ")");
    expect((await names.allTextContents()).some(name => /\*\*\*-[a-f0-9]{6}/.test(name))).toBe(true);
    await role(page, "analyst");
    await expect.poll(async () => {
      const visible = (await names.allTextContents()).filter(name => name !== "NULL");
      return visible.length > 0 && visible.every(name => !name.includes("***"));
    }).toBe(true);
  });
});

test("Analyst approves and restores the unresolved HawkSoft alias", async ({ page }) => {
  const coverage = async () => (await json(page, "/api/quality")).mapping_coverage.find(r => r.source_system === "HawkSoft");
  await page.goto("/#quality");
  const baseline = await coverage();
  expect(baseline.unresolved).toBe(207);
  const approve = button(page, /Approve Grt Lakes Mutual/);
  await expect(approve).toBeDisabled();
  await role(page, "analyst");
  await approve.click();
  await expect(page.getByRole("status")).toContainText("Revenue rerun complete", { timeout: 90000 });
  expect(await coverage()).toMatchObject({ unresolved: 0, alias_approved: true });
  expect((await coverage()).mapping_version).not.toBe(baseline.mapping_version);
  await button(page, "Restore baseline and rerun revenue").click();
  await expect(approve).toBeEnabled({ timeout: 90000 });
  expect(await coverage()).toMatchObject({ unresolved: 207, mapping_version: baseline.mapping_version });
});

test("claims upload profiles, lands, queries and offboards the fixture", async ({ page }) => {
  const name = "carrier_claims_2024";
  const keys = { agency_id: "gold.dim_agency.agency_id", carrier_id: "gold.dim_carrier.carrier_id",
    sub_line_code: "gold.dim_line_of_business.sub_line_code", period: "gold.dim_date.period" };
  await page.goto("/#dictionary");
  await button(page, "+ Add data source").click();
  await page.locator('input[type="file"]').setInputFiles(path.join(__dirname, "../data/insurance/samples", name + ".json"));
  await button(page, "Profile source").click();
  await expect(page.getByRole("heading", { name: /2\. Profile:.*17 rows/ })).toBeVisible();
  await button(page, "Suggest linkages with AI").click();
  await expect(page.getByRole("heading", { name: /3\. Linkages/ })).toBeVisible();
  for (const field of await page.getByLabel(/^Relation for /).all()) {
    const column = (await field.getAttribute("aria-label")).replace("Relation for ", "");
    await field.selectOption(column in keys ? "join_key" : "new");
    if (column in keys) await page.getByLabel("Target for " + column, { exact: true }).fill(keys[column]);
  }
  await button(page, "Validate").click();
  await expect(page.getByRole("heading", { name: /4\. Validation/ })).toBeVisible();
  await button(page, "Generate plan").click();
  await page.getByRole("checkbox", { name: /I reviewed plan/ }).check();
  await button(page, /^Accept (with warnings & implement|& implement)$/).click();
  await expect(page.locator(".implemented")).toContainText("gold.carrier_claims_2024 (16 rows)", { timeout: 120000 });
  await button(page, "Close and view dictionary").click();
  const response = await page.request.post("/api/query", { data: { sql:
    "SELECT count(*), sum(paid_usd), sum(case_reserve_usd) FROM gold.carrier_claims_2024 WHERE cat_event_code = 'DEMO-SEP24-STORM'" } });
  expect(response.ok()).toBe(true);
  expect((await response.json()).rows).toEqual([[8, 324700, 120400]]);
  page.once("dialog", dialog => dialog.accept());
  const remove = button(page, "Remove " + name);
  await remove.click();
  await expect(remove).toHaveCount(0, { timeout: 120000 });
  expect((await json(page, "/api/dictionary")).datasets.some(d => d.dataset === "gold." + name)).toBe(false);
});
