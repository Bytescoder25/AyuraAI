/** Signing in and up. The error from the server is what the reader must see. */
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const push = vi.fn();
const refresh = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, refresh }) }));
vi.mock("@/components/auth/AuthProvider", () => ({ useAuth: () => ({ refresh }) }));
vi.mock("@/lib/api", () => ({
  login: vi.fn(),
  register: vi.fn(),
}));

import { AuthForm } from "../AuthForm";
import { login, register } from "@/lib/api";

describe("AuthForm", () => {
  beforeEach(() => vi.clearAllMocks());

  it("asks for a name only when creating an account", () => {
    const { unmount } = render(<AuthForm mode="login" />);
    expect(screen.queryByLabelText(/name/i)).not.toBeInTheDocument();
    unmount();
    render(<AuthForm mode="register" />);
    expect(screen.getByLabelText(/name/i)).toBeInTheDocument();
  });

  it("requires ten characters when registering, matching the server", () => {
    render(<AuthForm mode="register" />);
    expect(screen.getByLabelText(/password/i)).toHaveAttribute("minlength", "10");
  });

  it("signs in and sends the reader onward", async () => {
    vi.mocked(login).mockResolvedValue({ user_id: 1, email: "a@b.com", display_name: null, created_at: "" });
    render(<AuthForm mode="login" />);
    await userEvent.type(screen.getByLabelText(/email/i), "a@b.com");
    await userEvent.type(screen.getByLabelText(/password/i), "a-long-password");
    await userEvent.click(screen.getByRole("button", { name: /sign in/i }));
    expect(login).toHaveBeenCalledWith("a@b.com", "a-long-password");
    expect(push).toHaveBeenCalledWith("/");
  });

  it("shows what the server said went wrong", async () => {
    vi.mocked(login).mockRejectedValue(new Error("That email and password do not match."));
    render(<AuthForm mode="login" />);
    await userEvent.type(screen.getByLabelText(/email/i), "a@b.com");
    await userEvent.type(screen.getByLabelText(/password/i), "wrong-password");
    await userEvent.click(screen.getByRole("button", { name: /sign in/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/do not match/);
  });

  it("passes the name through when one is given", async () => {
    vi.mocked(register).mockResolvedValue({ user_id: 1, email: "a@b.com", display_name: "Reader", created_at: "" });
    render(<AuthForm mode="register" />);
    await userEvent.type(screen.getByLabelText(/name/i), "Reader");
    await userEvent.type(screen.getByLabelText(/email/i), "a@b.com");
    await userEvent.type(screen.getByLabelText(/password/i), "a-long-password");
    await userEvent.click(screen.getByRole("button", { name: /create account/i }));
    expect(register).toHaveBeenCalledWith("a@b.com", "a-long-password", "Reader");
  });
});
