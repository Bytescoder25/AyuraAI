import Link from "next/link";

export function Navbar() {
  return (
    <header className="border-b border-rule bg-cream/90 backdrop-blur sticky top-0 z-20">
      <nav className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-4 py-3">
        <Link href="/" className="flex items-baseline gap-2">
          <span className="text-xl font-semibold text-saffron">Ayura</span>
          <span className="hidden text-sm text-ink-soft sm:inline">the Charaka Samhita, searchable</span>
        </Link>
        <div className="flex items-center gap-1 text-sm">
          <Link href="/" className="rounded px-3 py-1.5 text-ink-soft hover:bg-parchment hover:text-ink">Ask</Link>
          <Link href="/explore" className="rounded px-3 py-1.5 text-ink-soft hover:bg-parchment hover:text-ink">Explore</Link>
          <Link href="/about" className="rounded px-3 py-1.5 text-ink-soft hover:bg-parchment hover:text-ink">About</Link>
        </div>
      </nav>
    </header>
  );
}
