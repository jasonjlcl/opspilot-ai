import { expect, test } from "@playwright/test";

test("delivery results, evidence, and history stay scoped to the demo identity", async ({ page, baseURL }) => {
  const unexpectedRequests: string[] = [];
  await page.context().route("**/*", (route) => {
    const url = new URL(route.request().url());
    if (url.origin === baseURL) return route.continue();
    unexpectedRequests.push(url.origin);
    return route.abort();
  });

  await page.goto("/");
  const analysis = page.getByRole("region", { name: "Analysis" });
  const history = page.getByRole("region", { name: "Recent investigations" });
  const evidence = page.getByRole("complementary", { name: "Evidence" });
  const question = "Why did our on-time delivery rate decrease last month?";
  const savedRun = history.getByRole("button", { name: question, exact: true });

  await test.step("run the reference investigation and check its evidence", async () => {
    await page.getByRole("button", { name: "Run analysis", exact: true }).click();
    const table = analysis.getByRole("table", { name: "Delivery counts by reporting month" });
    await expect(table.getByRole("row", { name: /Nov 2025/ }).getByRole("cell"))
      .toHaveText(["930", "1,000", "93.0%"]);
    await expect(table.getByRole("row", { name: /Dec 2025/ }).getByRole("cell"))
      .toHaveText(["860", "1,000", "86.0%"]);
    await expect(analysis.getByText("−7.0 pp", { exact: true })).toBeVisible();
    await expect(analysis.getByText("60 of 70", { exact: true })).toBeVisible();

    const chart = analysis.getByRole("figure").filter({ hasText: "On-time delivery rate" });
    await expect(chart).toContainText("93.0%");
    await expect(chart).toContainText("86.0%");
    await analysis.getByText("Investigation progress", { exact: true }).click();
    await expect(analysis.getByRole("listitem")).toHaveText([
      "Investigation queued",
      "Investigation started",
      "Delivery metric identified",
      "Query scope and dates checked",
      "Delivery query finished",
      "Analysis prepared",
      "Investigation completed",
    ]);
    await expect(evidence.getByText("harbor-finch-v1")).toBeVisible();
    await evidence.getByText("View executed SQL", { exact: true }).click();
    await expect(evidence.locator("pre")).toContainText("FROM delivery_fact");
    await expect(evidence.locator("pre")).toContainText(":organization");
  });

  await test.step("reload and recover the original result and timeline", async () => {
    await expect(savedRun).toHaveCount(1);
    await page.reload();
    await expect(analysis.getByRole("heading", { name: "Ready to investigate" })).toBeVisible();
    await savedRun.click();
    await expect(analysis.getByText("−7.0 pp", { exact: true })).toBeVisible();
    await expect(savedRun).toHaveCount(1);
    await analysis.getByText("Investigation progress", { exact: true }).click();
    await expect(analysis.getByText("Investigation completed", { exact: true })).toBeVisible();
  });

  await test.step("download an authorized report from the reopened run", async () => {
    const csv = page.waitForEvent("download");
    await evidence.getByRole("button", { name: "Download CSV", exact: true }).click();
    expect((await csv).suggestedFilename()).toMatch(/^opspilot-[\da-f-]+\.csv$/);
    const printable = page.waitForEvent("download");
    await evidence.getByRole("button", { name: "Download printable report" }).click();
    expect((await printable).suggestedFilename()).toMatch(/^opspilot-[\da-f-]+\.html$/);
  });

  await test.step("deny an out-of-scope request before the query", async () => {
    await page.getByLabel("Demo identity").selectOption("east-analyst");
    await expect(savedRun).toHaveCount(0);
    await page.getByLabel("Investigation question").fill("Compare North Hub on-time deliveries in November and December.");
    await page.getByRole("button", { name: "Run analysis", exact: true }).click();
    await expect(analysis.getByRole("alert")).toContainText("cannot access the requested data");
    await expect(analysis.getByRole("table")).toHaveCount(0);
    await expect(evidence.getByText("View executed SQL")).toHaveCount(0);
    await expect(evidence.getByRole("button", { name: "Download CSV" })).toHaveCount(0);
    await analysis.getByText("Investigation progress", { exact: true }).click();
    await expect(analysis.getByRole("listitem")).toHaveText([
      "Investigation queued",
      "Investigation started",
      "Delivery metric identified",
      "Investigation ended with an error",
    ]);
  });

  expect(unexpectedRequests).toEqual([]);
});
