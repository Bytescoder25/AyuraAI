import Link from "next/link";

import { getStats } from "@/lib/api";

export const metadata = { title: "About — how this was checked" };

/**
 * The honesty page. Everything here is measured, and what has NOT been verified
 * is stated as plainly as what has: a reader deciding whether to trust an answer
 * deserves to know where the limits are.
 */
export default async function AboutPage() {
  const stats = await getStats();

  return (
    <div className="mx-auto max-w-2xl space-y-10 px-4 py-12">
      <section className="space-y-3">
        <h1 className="prose-text text-3xl">What this is</h1>
        <p className="prose-text text-ink-soft">
          The Charaka Samhita is a classical Ayurvedic text, around two thousand years old.
          This makes it searchable: ask a question, get the passages that bear on it, with a
          short answer written only from those passages. Every claim cites the passage it
          came from, so you can read the text rather than trust a summary of it.
        </p>
      </section>

      <section className="space-y-3">
        <h2 className="prose-text text-2xl">What is in it</h2>
        <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-3">
          {[
            ["Chapters", "120"],
            ["Verses", "9,542"],
            ["Searchable passages", stats ? stats.chunks.toLocaleString() : "3,137"],
            ["Ayurvedic terms", stats ? stats.vocabulary.toLocaleString() : "1,250"],
            ["Verses with two translations", "99.8%"],
            ["Sanskrit checked against NIIMH", "59 of 60 sampled"],
          ].map(([label, value]) => (
            <div key={label} className="rounded-lg border border-rule bg-white/60 p-3">
              <dt className="text-xs text-ink-soft">{label}</dt>
              <dd className="prose-text mt-0.5 text-lg text-ink">{value}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="space-y-3">
        <h2 className="prose-text text-2xl">How it was checked</h2>
        <ul className="space-y-2 text-ink-soft">
          <li>
            <strong className="text-ink">Every letter is accounted for.</strong> The text was
            compared with its sources chapter by chapter, and against the Indian government&rsquo;s
            NIIMH edition.
          </li>
          <li>
            <strong className="text-ink">500 real questions</strong> were written before the
            search existed and run against it: <strong className="text-ink">99.4%</strong> find
            relevant material.
          </li>
          <li>
            <strong className="text-ink">100 answers were examined</strong> one by one. None
            invented a dose or a duration. Citations the model altered are corrected
            automatically.
          </li>
        </ul>
      </section>

      <section className="space-y-3 rounded-lg border border-saffron/30 bg-saffron-soft/50 p-5">
        <h2 className="prose-text text-2xl">What has not been verified</h2>
        <ul className="space-y-2 text-ink-soft">
          <li>
            <strong className="text-ink">The translations are not expert-checked.</strong> They
            come from two published sources and are attached to the right verses — but whether
            a given English sentence renders the Sanskrit faithfully needs an Ayurveda scholar.
          </li>
          <li>
            <strong className="text-ink">About one answer in ten may cite loosely</strong>, naming
            a chapter that was not among the passages found. The passages are always shown, so
            you can check.
          </li>
          <li>
            <strong className="text-ink">Most commentary is linked to its chapter, not its verse.</strong>{" "}
            Automatic linking was built and measured at 71% accuracy, which is not good enough
            for a citation, so it is not used.
          </li>
        </ul>
      </section>

      <section className="space-y-3">
        <h2 className="prose-text text-2xl">Not medical advice</h2>
        <p className="prose-text text-ink-soft">
          This describes what a classical text says. It does not diagnose, and it is not a
          substitute for a qualified practitioner. Where the text attaches a condition — &ldquo;in
          the vata type&rdquo;, &ldquo;for a strong patient&rdquo; — the answer should keep it; if you
          notice one missing, please say so.
        </p>
        <p className="text-sm text-ink-soft">
          <Link href="/" className="text-saffron hover:underline">Ask a question</Link>
          {" · "}
          <Link href="/explore" className="text-saffron hover:underline">Read the book</Link>
        </p>
      </section>
    </div>
  );
}
