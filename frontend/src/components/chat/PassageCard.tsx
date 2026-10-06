"use client";

import { useState } from "react";

import type { Passage } from "@/lib/api";

/**
 * A passage, open or closed. 69% of answers are built from several passages that
 * each only touch the question, so this is not a footnote: it is what the text
 * actually says, and the reader must be able to read it.
 */
export function PassageCard({ passage, highlighted }: { passage: Passage; highlighted?: boolean }) {
  const [open, setOpen] = useState(false);
  const isCommentary = passage.kind === "commentary";
  const preview = passage.text.slice(0, 220);

  return (
    <article
      id={`passage-${passage.chunk_id}`}
      className={`rounded-lg border bg-white/60 p-4 transition ${
        highlighted ? "border-saffron ring-2 ring-saffron/30" : "border-rule"
      }`}
    >
      <header className="mb-2 flex flex-wrap items-center gap-2">
        <span
          className={`rounded px-2 py-0.5 text-xs font-medium ${
            isCommentary ? "bg-forest-soft text-forest" : "bg-saffron-soft text-saffron"
          }`}
        >
          {isCommentary ? "commentary" : "verse"}
        </span>
        <cite className="text-sm not-italic text-ink-soft">{passage.citation}</cite>
      </header>

      <p className="prose-text text-[15px] text-ink">
        {open || passage.text.length <= 220 ? passage.text : `${preview}…`}
      </p>

      {passage.text.length > 220 && (
        <button
          type="button"
          onClick={() => setOpen((was) => !was)}
          className="mt-2 text-sm text-saffron hover:underline"
        >
          {open ? "Show less" : "Read the whole passage"}
        </button>
      )}

      {passage.tags.length > 0 && (
        <ul className="mt-3 flex flex-wrap gap-1.5">
          {passage.tags.slice(0, 6).map((tag) => (
            <li key={tag} className="rounded bg-parchment px-1.5 py-0.5 text-xs text-ink-soft">
              {tag}
            </li>
          ))}
        </ul>
      )}
    </article>
  );
}
