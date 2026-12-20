import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
test.beforeEach(async ({ page }) => {
  await page.goto("/#" + process.env.PARADOX_TEST_TOKEN);
  await expect(page.getByText("VERIFIED", { exact: true })).toBeVisible();
});
test("overview accessibility, keyboard and stream loss", async ({
  page,
  context,
}) => {
  await expect
    .poll(() =>
      page.locator(".map canvas").evaluateAll((canvases) =>
        canvases.some((canvas) => {
          const c = canvas as HTMLCanvasElement;
          if (!c.width || !c.height) return false;
          const pixels = c
            .getContext("2d")
            ?.getImageData(0, 0, c.width, c.height).data;
          return (
            pixels &&
            pixels.filter((v, i) => i % 4 === 1 && v > 200).length > 300
          );
        }),
      ),
    )
    .toBe(true);
  await page.screenshot({ path: "test-results/overview.png", fullPage: true });
  const report = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
    .analyze();
  expect(
    report.violations.map((v) => [v.id, v.nodes.map((n) => n.target)]),
  ).toEqual([]);
  await page.getByRole("button", { name: "Network Atlas" }).focus();
  await page.keyboard.press("Enter");
  await expect(
    page.getByRole("heading", { name: "Directed links" }),
  ).toBeVisible();
  await context.setOffline(true);
  await expect(page.getByText("UNKNOWN/STALE")).toBeVisible();
});
test("operator flow", async ({ page }) => {
  const click = (name: string) =>
    page.getByRole("button", { name, exact: true }).click();
  await click("Step");
  await click("Play");
  await click("Pause");
  await click("Resource Ledger");
  await page
    .locator("form")
    .filter({ hasText: "Reserve" })
    .getByRole("spinbutton")
    .fill("7");
  await click("Reserve");
  const row = page.locator(".row").filter({ hasText: "7 units" }).first();
  await expect(row).toBeVisible();
  await row.getByRole("button", { name: "cancel" }).click();
  await expect(row).toHaveCount(0);
  await click("Transfer Center");
  await click("Prepare transfer");
  await expect(page.getByText("In transit", { exact: true })).toBeVisible();
  await click("Partition Lab");
  await page.getByLabel("Disconnect", { exact: true }).check();
  await click("Apply link");
  await expect(page.getByText(/link · tick/)).toBeVisible();
  await click("Crash node A");
  await expect(page.getByText("UNKNOWN/STALE")).toBeVisible();
  await click("Restart node A");
  await click("Restore A → B");
  await click("Replay snapshot");
  await expect(page.getByText(/Replay matched/)).toBeVisible({
    timeout: 60000,
  });
  await page.getByLabel("Replay step").press("Home");
  await expect(page.getByText(/Historical step 0 /)).toBeVisible();
  await click("Next fault");
  await expect(page.getByText(/link A ·/)).toBeVisible();
  await click("Reconciliation Explorer");
  await click("Queue sync round");
  await click("Adaptive Optimizer");
  await click("Advertise demand");
  await click("Event Inspector");
  await page.getByLabel("Search events").fill("reserve");
  await page.locator(".list button").first().click();
  await expect(page.locator("pre")).toContainText("signature");
  await click("Node Explorer");
  await click("Settings");
  await page.getByLabel("Reduce motion").check();
  await page.setViewportSize({ width: 390, height: 844 });
  await click("Navigation");
  await click("Overview");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});
test("benchmark and downloads", async ({ page }) => {
  await page.getByRole("button", { name: "Research Lab" }).click();
  await page.getByText("Run comparison").click();
  await expect(page.getByText(/INTENTIONALLY UNSAFE disconnected/)).toBeVisible(
    { timeout: 90000 },
  );
  for (const ext of ["CSV", "JSON"]) {
    const file = page.waitForEvent("download");
    await page.getByText("Export " + ext).click();
    expect((await file).suggestedFilename()).toBe(
      "results." + ext.toLowerCase(),
    );
  }
});
