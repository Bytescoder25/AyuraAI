import Link from "next/link";
import { notFound } from "next/navigation";

import { VerseBlock } from "@/components/explore/VerseBlock";
import { getChapter } from "@/lib/api";

export default async function ChapterPage({
  params,
}: {
  params: Promise<{ sthana: string; chapter: string }>;
}) {
  const { sthana, chapter } = await params;
  const name = decodeURIComponent(sthana);

  let read;
  try {
    read = await getChapter(name, Number(chapter));
  } catch {
    notFound();
  }

  return (
    <div className="mx-auto max-w-3xl px-4 py-10">
      <nav className="mb-4 text-sm text-ink-soft">
        <Link href="/explore" className="hover:text-ink">Explore</Link>
        <span className="mx-2">/</span>
        <Link href={`/explore/${encodeURIComponent(name)}`} className="hover:text-ink">{name}</Link>
        <span className="mx-2">/</span>
        <span className="text-ink">Chapter {read.chapter}</span>
      </nav>

      <header className="mb-8 border-b border-rule pb-6">
        <h1 className="prose-text text-3xl text-ink">{read.title ?? `Chapter ${read.chapter}`}</h1>
        {read.title_sanskrit && (
          <p className="mt-1 text-ink-soft">{read.title_sanskrit}</p>
        )}
        <p className="mt-3 text-sm text-ink-soft">
          {read.verses.length} passages
          {read.commentary.length > 0 && ` · ${read.commentary.length} commentary pieces`}
        </p>
      </header>

      <div className="space-y-8">
        {read.verses.map((verse) => (
          <VerseBlock key={verse.passage_id} verse={verse} />
        ))}
      </div>

      {read.closing_lines.length > 0 && (
        <footer className="mt-10 space-y-3 rounded-lg bg-parchment/60 p-5">
          {read.closing_lines.map((line, index) => (
            <div key={index}>
              {line.sanskrit && <p className="devanagari text-[15px] text-ink">{line.sanskrit}</p>}
              {line.english && <p className="prose-text mt-1 text-sm italic text-ink-soft">{line.english}</p>}
            </div>
          ))}
        </footer>
      )}
    </div>
  );
}
