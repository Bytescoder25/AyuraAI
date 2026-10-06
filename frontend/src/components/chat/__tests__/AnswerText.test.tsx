/**
 * Citations are the product, not decoration.
 *
 * The backend repairs any citation the model alters, so one that reaches here
 * naming a passage must link to it — and one that names nothing must stay
 * visible, because a fault a reader can see beats one they cannot.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { AnswerText } from "../AnswerText";
import { passage } from "@/test/fixtures";

describe("AnswerText", () => {
  it("turns a citation into a link to its passage", () => {
    render(
      <AnswerText
        text="Fasting is advised [Charaka Samhita, Chikitsasthana 3.112-142]."
        passages={[passage({ citation: "Charaka Samhita, Chikitsasthana 3.112-142", chunk_id: "c3" })]}
      />,
    );
    const link = screen.getByRole("link", { name: /Chikitsasthana 3.112-142/ });
    expect(link).toHaveAttribute("href", "#passage-c3");
  });

  it("leaves a citation that names no passage visible, and not a link", () => {
    render(
      <AnswerText
        text="It says so [Charaka Samhita, Kalpasthana 7.2]."
        passages={[passage({ citation: "Charaka Samhita, Sutrasthana 13.9-11" })]}
      />,
    );
    expect(screen.getByText(/Kalpasthana 7.2/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Kalpasthana/ })).not.toBeInTheDocument();
  });

  it("keeps the words of the answer around the citations", () => {
    render(
      <AnswerText
        text="Ghee is best [Charaka Samhita, Sutrasthana 13.9-11] for oleation."
        passages={[passage({ citation: "Charaka Samhita, Sutrasthana 13.9-11" })]}
      />,
    );
    expect(screen.getByText(/Ghee is best/)).toBeInTheDocument();
    expect(screen.getByText(/for oleation/)).toBeInTheDocument();
  });

  it("renders an answer with no citations at all", () => {
    render(<AnswerText text="The passages I found do not cover this." passages={[]} />);
    expect(screen.getByText(/do not cover this/)).toBeInTheDocument();
  });
});
