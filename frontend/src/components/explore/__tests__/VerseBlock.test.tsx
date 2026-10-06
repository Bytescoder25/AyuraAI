/** Reading a verse: Sanskrit first, then the translation, with the rest on request. */
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { VerseBlock } from "../VerseBlock";
import type { Verse } from "@/lib/api";

function verse(overrides: Partial<Verse> = {}): Verse {
  return {
    passage_id: "sutrasthana_ch13_v009-012",
    verse_start: 9,
    verse_end: 12,
    pada: null,
    section: "Sources of lipids",
    sanskrit: "सर्पिस्तैलं वसा मज्जा",
    transliteration: "sarpistailaṁ vasā majjā",
    english: "Ghee, oil, muscle fat and bone marrow.",
    english_alt: "Clarified butter, oil, fat and marrow.",
    ...overrides,
  };
}

describe("VerseBlock", () => {
  it("labels a range of verses, and a single verse plainly", () => {
    const { unmount } = render(<VerseBlock verse={verse()} />);
    expect(screen.getByText("9–12")).toBeInTheDocument();
    unmount();
    render(<VerseBlock verse={verse({ verse_start: 9, verse_end: 9 })} />);
    expect(screen.getByText("9")).toBeInTheDocument();
  });

  it("shows the Sanskrit and the translation together", () => {
    render(<VerseBlock verse={verse()} />);
    expect(screen.getByText(/सर्पिस्तैलं/)).toBeInTheDocument();
    expect(screen.getByText(/Ghee, oil/)).toBeInTheDocument();
  });

  it("keeps the second translation out of the way until wanted", async () => {
    render(<VerseBlock verse={verse()} />);
    expect(screen.queryByText(/Clarified butter/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /second translation/i }));
    expect(screen.getByText(/Clarified butter/)).toBeInTheDocument();
  });

  it("offers nothing to toggle when there is no second translation", () => {
    render(<VerseBlock verse={verse({ english_alt: null, transliteration: null })} />);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });
});
