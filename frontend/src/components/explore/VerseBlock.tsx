"use client";

import { useState } from "react";

import type { Verse } from "@/lib/api";

/**
 * One verse as a reader wants it: the Sanskrit, then the translation, with the
 * second translation and the transliteration a click away rather than crowding it.
 *
 * 99.8% of passages carry two independent translations; showing both at once
 * makes the page unreadable, hiding the second one entirely wastes the work.
 */
export function VerseBlock({ verse }: { verse: Verse }) {
  const [showAlt, setShowAlt] = useState(false);
  const [showTranslit, setShowTranslit] = useState(false);
  const label = verse.verse_start === verse.verse_end
    ? `${verse.verse_start}`
    : `${verse.verse_start}–${verse.verse_end}`;

  return (
    <article className="scroll-mt-20" id={`verse-${verse.verse_start}`}>
      <div className="mb-2 flex items-center gap-3">
        <span className="rounded bg-saffron-soft px-2 py-0.5 text-xs font-medium text-saffron">
          {label}
        </span>
        {verse.section && <span className="text-xs text-ink-soft">{verse.section}</span>}
      </div>

      {verse.sanskrit && (
        <p className="devanagari mb-2 text-[17px] text-ink">{verse.sanskrit}</p>
      )}

      {showTranslit && verse.transliteration && (
        <p className="mb-2 text-sm italic text-ink-soft">{verse.transliteration}</p>
      )}

      {verse.english && <p className="prose-text text-[16px] text-ink">{verse.english}</p>}

      {showAlt && verse.english_alt && (
        <p className="prose-text mt-3 border-l-2 border-rule pl-4 text-[15px] text-ink-soft">
          {verse.english_alt}
        </p>
      )}

      <div className="mt-2 flex gap-4 text-xs text-ink-soft">
        {verse.english_alt && (
          <button type="button" onClick={() => setShowAlt((was) => !was)} className="hover:text-saffron">
            {showAlt ? "hide" : "show"} the second translation
          </button>
        )}
        {verse.transliteration && (
          <button type="button" onClick={() => setShowTranslit((was) => !was)} className="hover:text-saffron">
            {showTranslit ? "hide" : "show"} transliteration
          </button>
        )}
      </div>
    </article>
  );
}
