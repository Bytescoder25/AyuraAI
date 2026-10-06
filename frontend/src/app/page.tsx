import { Ask } from "@/components/chat/Ask";
import { Disclaimer } from "@/components/layout/Disclaimer";

export default function Home() {
  return (
    <div className="mx-auto max-w-3xl px-4 py-10 sm:py-16">
      <section className="mb-8 space-y-3">
        <h1 className="prose-text text-3xl text-ink sm:text-4xl">
          Ask the <span className="text-saffron">Charaka Samhita</span>
        </h1>
        <p className="max-w-xl text-ink-soft">
          All 120 chapters and 9,542 verses, searchable. Every answer shows the passages
          it came from, so you can read the text rather than take our word for it.
        </p>
      </section>

      <Ask />

      <Disclaimer className="mt-10" />
    </div>
  );
}
