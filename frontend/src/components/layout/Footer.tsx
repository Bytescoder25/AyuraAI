import Link from "next/link";

import { Disclaimer } from "./Disclaimer";

export function Footer() {
  return (
    <footer className="mt-16 border-t border-rule bg-parchment/50">
      <div className="mx-auto max-w-5xl space-y-3 px-4 py-8">
        <Disclaimer />
        <p className="text-xs text-ink-soft">
          Text from the Charaka Samhita, drawn from two published translations and checked
          against the NIIMH edition.{" "}
          <Link href="/about" className="underline decoration-rule underline-offset-2 hover:text-ink">
            How it was checked
          </Link>
          .
        </p>
      </div>
    </footer>
  );
}
