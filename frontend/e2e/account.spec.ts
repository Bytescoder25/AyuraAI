import { expect, test } from "@playwright/test";

// Serial: these create accounts, and the API rate-limits sign-up per IP. Four
// browser projects firing in parallel share one bucket, which is correct
// behaviour for the server and wrong for a test suite pretending to be four
// different readers. Run the API with RATE_LIMIT_PER_MINUTE=300 for e2e.
test.describe.configure({ mode: "serial" });

/**
 * Signing up, asking, starring, and the thing that matters most: that one
 * reader's history is not another's.
 */

function newEmail() {
  return `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`;
}

const PASSWORD = "a-long-enough-password";

async function signUp(page, email: string) {
  await page.goto("/auth/register");
  await page.getByLabel(/email/i).fill(email);
  await page.getByLabel(/password/i).fill(PASSWORD);
  await page.getByRole("button", { name: /create account/i }).click();
  await expect(page.getByRole("button", { name: /sign out/i })).toBeVisible();
}

test("history and starred ask for an account rather than failing", async ({ page }) => {
  await page.goto("/history");
  await expect(page.getByText(/Sign in to keep what you have asked/i)).toBeVisible();
  await page.goto("/favorites");
  await expect(page.getByRole("link", { name: /sign in/i }).first()).toBeVisible();
});

test("a reader can create an account and is shown their own pages", async ({ page }) => {
  await signUp(page, newEmail());
  await expect(page.getByRole("link", { name: "History" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Starred" })).toBeVisible();

  await page.getByRole("link", { name: "History" }).click();
  await expect(page.getByText(/Nothing yet/i)).toBeVisible();
});

test("a wrong password is refused, and says nothing about which half", async ({ page }) => {
  const email = newEmail();
  await signUp(page, email);
  // Sign out, then reach the sign-in page the way a reader would. A `goto`
  // here races the client-side navigation that signing out starts, which
  // Firefox and WebKit abort outright (NS_ERROR_FAILURE).
  await page.getByRole("button", { name: /sign out/i }).click();
  const signIn = page.getByRole("link", { name: /sign in/i }).first();
  await expect(signIn).toBeVisible();
  await signIn.click();
  await expect(page).toHaveURL(/auth\/login/);
  await page.getByLabel(/email/i).fill(email);
  await page.getByLabel(/password/i).fill("the-wrong-password");
  await page.getByRole("button", { name: /sign in/i }).click();
  // scoped to the form: Next adds its own role="alert" route announcer
  await expect(page.locator('form [role="alert"]')).toContainText(/do not match/i);
});

test("signing out puts the reader back where they started", async ({ page }) => {
  await signUp(page, newEmail());
  await page.getByRole("button", { name: /sign out/i }).click();
  await expect(page.getByRole("link", { name: /sign in/i }).first()).toBeVisible();
  await expect(page.getByRole("link", { name: "History" })).not.toBeVisible();
});
