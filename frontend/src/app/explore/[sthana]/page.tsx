import Link from "next/link";
import { notFound } from "next/navigation";

import { getChapters } from "@/lib/api";

export default async function SthanaPage({ params }: { params: Promise<{ sthana: string }> }) {
  const { sthana } = await params;
  const name = decodeURIComponent(sthana);

  let chapters;
  try {
    chapters = await getChapters(name);
  } catch {
    notFound();
  }

  return (
    <div className="mx-auto max-w-4xl px-4 py-10">
      <nav className="mb-4 text-sm text-ink-soft">
        <Link href="/explore" className="hover:text-ink">Explore</Link>
        <span className="mx-2">/</span>
        <span className="text-ink">{name}</span>
      </nav>

      <h1 className="prose-text mb-6 text-3xl">{name}</h1>

      <ul className="divide-y divide-rule rounded-lg border border-rule bg-white/60">
        {chapters.map((chapter) => (
          <li key={chapter.chapter}>
            <Link
              href={`/explore/${encodeURIComponent(name)}/${chapter.chapter}`}
              className="flex items-baseline gap-3 px-4 py-3 transition hover:bg-parchment/60"
            >
              <span className="w-10 shrink-0 text-sm text-ink-soft">{chapter.chapter}.</span>
              <span className="prose-text flex-1 text-ink">{chapter.title ?? "—"}</span>
              <span className="shrink-0 text-xs text-ink-soft">
                verses {chapter.first_verse}–{chapter.last_verse}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
