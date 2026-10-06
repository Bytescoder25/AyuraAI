import { expect, test } from "@playwright/test";

/**
 * Reading the book. None of this needs an account, which is the point: a reader
 * should be able to walk from the eight sthanas to a verse without signing in.
 */

test("the front page offers a way in", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Charaka Samhita");
  await expect(page.getByPlaceholder(/Ask about/)).toBeVisible();
  // the disclaimer is on every screen that answers, not buried on a page nobody opens
  await expect(page.getByText(/not medical advice/i).first()).toBeVisible();
});

test("a reader can walk from the sthanas to a verse", async ({ page }) => {
  await page.goto("/explore");
  await expect(page.getByRole("heading", { name: /eight sthanas/i })).toBeVisible();

  await page.getByRole("link", { name: /Sutrasthana/ }).first().click();
  await expect(page).toHaveURL(/explore\/Sutrasthana/);

  await page.getByRole("link", { name: /Oleation therapies/ }).click();
  await expect(page.getByRole("heading", { name: /Oleation therapies/ })).toBeVisible();
  // the Sanskrit is there, not only a translation of it
  await expect(page.locator(".devanagari").first()).toBeVisible();
});

test("the second translation is available but not in the way", async ({ page }) => {
  await page.goto("/explore/Sutrasthana/13");
  const toggle = page.getByRole("button", { name: /second translation/i }).first();
  await expect(toggle).toBeVisible();
  await toggle.click();
  await expect(page.getByRole("button", { name: /hide the second translation/i }).first()).toBeVisible();
});

test("a chapter that does not exist says so rather than breaking", async ({ page }) => {
  const response = await page.goto("/explore/Sutrasthana/999");
  expect(response?.status()).toBe(404);
  await expect(page.getByText(/Not in this book/i)).toBeVisible();
});

test("the about page states what has not been verified", async ({ page }) => {
  await page.goto("/about");
  await expect(page.getByText(/not expert-checked/i)).toBeVisible();
  await expect(page.getByText(/cite loosely/i)).toBeVisible();
});
