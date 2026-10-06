"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";

import { useAuth } from "@/components/auth/AuthProvider";

export function Navbar() {
  const { user, signOut } = useAuth();
  const router = useRouter();

  return (
    <header className="sticky top-0 z-20 border-b border-rule bg-cream/90 backdrop-blur">
      <nav className="mx-auto flex max-w-5xl items-center justify-between gap-3 px-4 py-3">
        <Link href="/" className="flex items-baseline gap-2">
          <span className="text-xl font-semibold text-saffron">Ayura</span>
          <span className="hidden text-sm text-ink-soft sm:inline">the Charaka Samhita, searchable</span>
        </Link>

        <div className="flex items-center gap-0.5 text-sm">
          <Link href="/" className="rounded px-2.5 py-1.5 text-ink-soft hover:bg-parchment hover:text-ink">Ask</Link>
          <Link href="/explore" className="rounded px-2.5 py-1.5 text-ink-soft hover:bg-parchment hover:text-ink">Explore</Link>
          {user && (
            <>
              <Link href="/history" className="rounded px-2.5 py-1.5 text-ink-soft hover:bg-parchment hover:text-ink">History</Link>
              <Link href="/favorites" className="rounded px-2.5 py-1.5 text-ink-soft hover:bg-parchment hover:text-ink">Starred</Link>
            </>
          )}
          <Link href="/about" className="hidden rounded px-2.5 py-1.5 text-ink-soft hover:bg-parchment hover:text-ink sm:block">About</Link>

          {user ? (
            <button
              type="button"
              onClick={async () => { await signOut(); router.push("/"); router.refresh(); }}
              className="ml-1 rounded border border-rule px-2.5 py-1.5 text-ink-soft hover:border-saffron hover:text-saffron"
              title={user.email}
            >
              Sign out
            </button>
          ) : (
            <Link href="/auth/login" className="ml-1 rounded bg-saffron px-3 py-1.5 text-white hover:bg-saffron/90">
              Sign in
            </Link>
          )}
        </div>
      </nav>
    </header>
  );
}
