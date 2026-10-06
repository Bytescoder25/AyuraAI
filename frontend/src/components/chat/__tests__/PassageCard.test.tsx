/** The passage is what the reader came for; the Sanskrit must be reachable. */
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { PassageCard } from "../PassageCard";
import { passage } from "@/test/fixtures";

vi.mock("@/components/auth/AuthProvider", () => ({
  useAuth: () => ({ user: null, loading: false, refresh: vi.fn(), signOut: vi.fn() }),
}));

describe("PassageCard", () => {
  it("shows the citation and marks whose voice it is", () => {
    render(<PassageCard passage={passage({ kind: "commentary" })} />);
    expect(screen.getByText("commentary")).toBeInTheDocument();
    expect(screen.getByText(/Sutrasthana 13.9-11/)).toBeInTheDocument();
  });

  it("hides the Sanskrit until it is asked for", async () => {
    render(<PassageCard passage={passage({ sanskrit: "सर्पिस्तैलं वसा मज्जा" })} />);
    expect(screen.queryByText(/सर्पिस्तैलं/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /show the Sanskrit/i }));
    expect(screen.getByText(/सर्पिस्तैलं/)).toBeInTheDocument();
  });

  it("offers no Sanskrit toggle for commentary, which has none", () => {
    render(<PassageCard passage={passage({ kind: "commentary", sanskrit: null })} />);
    expect(screen.queryByRole("button", { name: /Sanskrit/i })).not.toBeInTheDocument();
  });

  it("truncates a long passage and can open it", async () => {
    const long = "व".repeat(0) + "A long passage. ".repeat(40);
    render(<PassageCard passage={passage({ text: long })} />);
    expect(screen.getByText(/…$/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Read the whole passage/i }));
    expect(screen.getByRole("button", { name: /Show less/i })).toBeInTheDocument();
  });

  it("does not offer starring to a reader who is not signed in", () => {
    render(<PassageCard passage={passage()} />);
    expect(screen.queryByRole("button", { name: /star/i })).not.toBeInTheDocument();
  });
});
