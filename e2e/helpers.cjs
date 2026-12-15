const { expect, test } = require("@playwright/test");

function demo() {
  test.beforeEach(async ({ page }) => {
    const health = await page.request.get("/api/health");
    expect(health.ok()).toBe(true);
    expect((await health.json()).llm_provider).toBe("none");
  });
}

const button = (page, name) => page.getByRole("button", { name, exact: typeof name === "string" });
const tab = (page, name) => page.getByRole("tab", { name, exact: true }).click();
const role = (page, value) => page.getByLabel("Data role").selectOption(value);
async function json(page, path) {
  const response = await page.request.get(path);
  expect(response.ok()).toBe(true);
  return response.json();
}

async function dictionaryTest(page, dataset, verifyPreview) {
  await page.goto("/#dictionary");
  await page.getByRole("searchbox").fill(dataset);
  const table = page.locator(".dict-table").filter({ has: page.getByRole("heading", { name: dataset, exact: true }) });
  await button(table, "Preview").click();
  const results = table.getByLabel("Query results");
  await expect(results.locator("tbody tr")).toHaveCount(50);
  await verifyPreview?.(results);
  await button(table, "Query").click();
  await table.getByLabel("SQL query").fill("SELECT invalid_regression_column");
  await button(table, "Run query").click();
  await expect(table.getByRole("alert")).toContainText(/invalid_regression_column/i);
  await button(table, "Ask in chat").click();
  await expect(page.getByLabel("Message")).toHaveValue("Tell me about " + dataset + ": what does it contain and what are notable patterns?");
  await expect(page.locator(".msg")).toHaveCount(0);
}

async function verifyJsonPreview(page) {
  await page.route("**/api/chat", route => route.fulfill({ json: {
    reply: "Tool preview fixture",
    steps: [{ tool: "query", args: { sql: "SELECT 1", max_rows: 20 },
      result: '{"period":"2022\\u201324","rows":[' + JSON.stringify("x".repeat(2000)) + "," +
        Array.from({ length: 35 }, (_, n) => JSON.stringify([n])).join(",") + ",…" }],
  } }));
  await page.goto("/#chat");
  await page.getByLabel("Message").fill("Show the tool preview");
  await button(page, "Send").click();
  await page.getByText("1 MCP tool call(s)", { exact: true }).click();
  await expect(page.getByLabel("Tool arguments")).toContainText('\n  "sql"');
  const result = page.getByLabel("Tool result");
  await expect(result).toContainText("2022–24");
  await expect(result).not.toContainText("\\u2013");
  expect(await result.evaluate(el => {
    el.scrollLeft = 50;
    el.scrollTop = 50;
    return { x: el.scrollLeft, y: el.scrollTop };
  })).toEqual({ x: 50, y: 50 });
}

module.exports = { demo, button, tab, role, json, dictionaryTest, verifyJsonPreview };
