"use client";

import { useState } from "react";

import { useAuth } from "@/components/auth/AuthProvider";
import { star, type Passage } from "@/lib/api";

/**
 * A passage, with its shloka.
 *
 * 69% of answers are built from several passages that each only touch the
 * question, so this is not a footnote: it is what the text actually says. The
 * Sanskrit is collapsed rather than hidden — a reader who wants the original
 * should not have to leave the page, and one who does not should not wade past it.
 */
export function PassageCard({ passage }: { passage: Passage }) {
  const { user } = useAuth();
  const [open, setOpen] = useState(false);
  const [showShloka, setShowShloka] = useState(false);
  const [starred, setStarred] = useState(false);

  const isCommentary = passage.kind === "commentary";
  const long = passage.text.length > 220;

  return (
    <article
      id={`passage-${passage.chunk_id}`}
      className="scroll-mt-20 rounded-lg border border-rule bg-white/60 p-4 target:border-saffron target:ring-2 target:ring-saffron/30 dark:bg-white/5"
    >
      <header className="mb-2 flex flex-wrap items-center gap-2">
        <span
          className={`rounded px-2 py-0.5 text-xs font-medium ${
            isCommentary ? "bg-forest-soft text-forest" : "bg-saffron-soft text-saffron"
          }`}
        >
          {isCommentary ? "commentary" : "verse"}
        </span>
        <cite className="flex-1 text-sm not-italic text-ink-soft">{passage.citation}</cite>
        {user && (
          <button
            type="button"
            onClick={async () => {
              await star({ chunk_id: passage.chunk_id }).catch(() => {});
              setStarred(true);
            }}
            className={`text-xs ${starred ? "text-saffron" : "text-ink-soft hover:text-saffron"}`}
            aria-label={starred ? "Starred" : "Star this passage"}
          >
            {starred ? "★ starred" : "☆ star"}
          </button>
        )}
      </header>

      {passage.sanskrit && showShloka && (
        <div className="mb-3 rounded bg-parchment/70 p-3 dark:bg-white/5">
          <p className="devanagari text-[16px] text-ink">{passage.sanskrit}</p>
          {passage.transliteration && (
            <p className="mt-2 text-sm italic text-ink-soft">{passage.transliteration}</p>
          )}
        </div>
      )}

      <p className="prose-text text-[15px] text-ink">
        {open || !long ? passage.text : `${passage.text.slice(0, 220)}…`}
      </p>

      <div className="mt-2 flex flex-wrap gap-4 text-sm">
        {long && (
          <button type="button" onClick={() => setOpen((was) => !was)} className="text-saffron hover:underline">
            {open ? "Show less" : "Read the whole passage"}
          </button>
        )}
        {passage.sanskrit && (
          <button
            type="button"
            onClick={() => setShowShloka((was) => !was)}
            className="text-ink-soft hover:text-saffron"
          >
            {showShloka ? "hide" : "show"} the Sanskrit
          </button>
        )}
      </div>

      {passage.tags.length > 0 && (
        <ul className="mt-3 flex flex-wrap gap-1.5">
          {passage.tags.slice(0, 6).map((tag) => (
            <li key={tag} className="rounded bg-parchment px-1.5 py-0.5 text-xs text-ink-soft dark:bg-white/10">
              {tag}
            </li>
          ))}
        </ul>
      )}
    </article>
  );
}
