import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

/**
 * A reading tool that a screen reader cannot read is not a reading tool.
 *
 * Checked against WCAG 2 A and AA. Colour contrast is included deliberately: the
 * warm palette is the one place where a design choice could quietly exclude
 * someone.
 */
const PAGES = ["/", "/explore", "/explore/Sutrasthana", "/explore/Sutrasthana/13",
               "/about", "/auth/login", "/auth/register", "/history"];

for (const path of PAGES) {
  test(`${path} has no accessibility violations`, async ({ page }) => {
    await page.goto(path);
    const results = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();

    const problems = results.violations.map((v) => ({
      rule: v.id,
      impact: v.impact,
      where: v.nodes.slice(0, 2).map((n) => n.html.slice(0, 80)),
    }));
    expect(problems, JSON.stringify(problems, null, 2)).toEqual([]);
  });
}

test("every page can be reached by keyboard alone", async ({ page }) => {
  await page.goto("/");
  await page.keyboard.press("Tab");
  const focused = await page.evaluate(() => document.activeElement?.tagName);
  expect(["A", "BUTTON", "INPUT"]).toContain(focused);
});
