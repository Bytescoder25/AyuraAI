import type { Passage } from "@/lib/api";

/** A passage, with sensible defaults, so each test states only what it cares about. */
export function passage(overrides: Partial<Passage> = {}): Passage {
  return {
    chunk_id: "sutrasthana_ch13_v009-011",
    citation: "Charaka Samhita, Sutrasthana 13.9-11",
    kind: "verse",
    sthana: "Sutrasthana",
    chapter: 13,
    verse_range: "9-11",
    text: "Ghee, oil, muscle fat and bone marrow are the best among the fats.",
    sanskrit: null,
    transliteration: null,
    score: 0.5,
    tags: [],
    ...overrides,
  };
}
