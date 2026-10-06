import Link from "next/link";

export default function NotFound() {
  return (
    <div className="mx-auto max-w-xl px-4 py-20 text-center">
      <h1 className="prose-text text-3xl text-ink">Not in this book</h1>
      <p className="mt-3 text-ink-soft">
        That page, sthana or chapter does not exist. The Charaka Samhita has eight sthanas
        and 120 chapters.
      </p>
      <p className="mt-6">
        <Link href="/explore" className="rounded-lg bg-saffron px-4 py-2 text-white hover:bg-saffron/90">
          Browse the book
        </Link>
      </p>
    </div>
  );
}
