import Link from "next/link";

import { getSthanas } from "@/lib/api";

export const metadata = { title: "Explore the Charaka Samhita" };

/** The eight sections of the book. A reader should be able to walk it, not only search it. */
export default async function ExplorePage() {
  // A build must not fail because the service happens to be down; the page says
  // so instead, which is also what a reader sees if it goes down later.
  let sthanas;
  try {
    sthanas = await getSthanas();
  } catch {
    return (
      <div className="mx-auto max-w-2xl px-4 py-16 text-center">
        <h1 className="prose-text text-2xl">The library is not answering</h1>
        <p className="mt-3 text-ink-soft">The text service is unavailable right now. Please try again shortly.</p>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-4xl px-4 py-10">
      <h1 className="prose-text mb-2 text-3xl">The eight sthanas</h1>
      <p className="mb-8 max-w-2xl text-ink-soft">
        The Charaka Samhita is arranged in eight sections. Together they hold 120 chapters
        and 9,542 verses.
      </p>

      <ul className="grid gap-3 sm:grid-cols-2">
        {sthanas.map((sthana) => (
          <li key={sthana.sthana}>
            <Link
              href={`/explore/${encodeURIComponent(sthana.sthana)}`}
              className="block rounded-lg border border-rule bg-white/60 p-4 transition hover:border-saffron hover:bg-white"
            >
              <div className="flex items-baseline justify-between gap-2">
                <h2 className="prose-text text-lg text-ink">{sthana.sthana}</h2>
                <span className="text-xs text-ink-soft">{sthana.number} of 8</span>
              </div>
              <p className="mt-1 text-sm text-ink-soft">
                {sthana.chapters} chapters · {sthana.verses.toLocaleString()} passages
              </p>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
