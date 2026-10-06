"use client";

import type { Passage } from "@/lib/api";

/**
 * The answer, with every [citation] turned into a link to the passage below it.
 *
 * Citations are the product, not decoration: they were repaired in the backend so
 * they always name a passage the model was actually given, and here they have to
 * take the reader to it.
 */
export function AnswerText({ text, passages }: { text: string; passages: Passage[] }) {
  const byCitation = new Map(passages.map((p) => [p.citation, p]));
  const parts = text.split(/(\[[^\]]{8,160}\])/g);

  return (
    <div className="prose-text space-y-3 text-[17px] text-ink">
      {parts.map((part, index) => {
        const citation = part.startsWith("[") && part.endsWith("]") ? part.slice(1, -1) : null;
        if (!citation) {
          return part.split("\n\n").map((paragraph, n) =>
            paragraph.trim() ? <p key={`${index}-${n}`}>{paragraph}</p> : null,
          );
        }
        const passage = byCitation.get(citation);
        if (!passage) {
          // A citation naming no passage is left visible on purpose: hiding it
          // would turn a fault the reader can catch into one they cannot.
          return (
            <span key={index} className="text-sm text-ink-soft" title="This reference was not among the passages found">
              [{citation}]
            </span>
          );
        }
        return (
          <a
            key={index}
            href={`#passage-${passage.chunk_id}`}
            className="mx-0.5 rounded bg-saffron-soft px-1.5 py-0.5 align-baseline text-[13px] font-medium text-saffron no-underline hover:bg-saffron hover:text-white"
          >
            {citation}
          </a>
        );
      })}
    </div>
  );
}
