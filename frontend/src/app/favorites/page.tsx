"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { useAuth } from "@/components/auth/AuthProvider";
import { getFavorites, unstar, type Favorite } from "@/lib/api";

export default function FavoritesPage() {
  const { user, loading } = useAuth();
  const [favorites, setFavorites] = useState<Favorite[]>([]);
  const [showSanskrit, setShowSanskrit] = useState<number | null>(null);

  useEffect(() => {
    if (user) getFavorites().then(setFavorites).catch(() => setFavorites([]));
  }, [user]);

  if (loading) return <p className="p-10 text-center text-ink-soft">One moment…</p>;

  if (!user) {
    return (
      <div className="mx-auto max-w-md px-4 py-20 text-center">
        <h1 className="prose-text text-2xl">Starred passages</h1>
        <p className="mt-3 text-ink-soft">Sign in to keep the passages you want to come back to.</p>
        <Link href="/auth/login" className="mt-6 inline-block rounded-lg bg-saffron px-4 py-2 text-white hover:bg-saffron/90">
          Sign in
        </Link>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-3xl px-4 py-10">
      <h1 className="prose-text mb-6 text-3xl">Starred</h1>

      {favorites.length === 0 ? (
        <p className="text-ink-soft">
          Nothing starred yet. Star a passage under any answer, or while{" "}
          <Link href="/explore" className="text-saffron hover:underline">reading a chapter</Link>.
        </p>
      ) : (
        <ul className="space-y-4">
          {favorites.map((favorite) => (
            <li key={favorite.favorite_id} className="rounded-lg border border-rule bg-white/60 p-4">
              <div className="mb-2 flex items-start justify-between gap-3">
                <cite className="text-sm not-italic text-ink-soft">{favorite.citation}</cite>
                <button
                  type="button"
                  onClick={async () => {
                    await unstar(favorite.favorite_id);
                    setFavorites((was) => was.filter((f) => f.favorite_id !== favorite.favorite_id));
                  }}
                  className="shrink-0 text-xs text-ink-soft hover:text-saffron"
                >
                  Unstar
                </button>
              </div>

              {favorite.note && (
                <p className="mb-2 rounded bg-parchment/60 px-3 py-1.5 text-sm italic text-ink-soft">
                  {favorite.note}
                </p>
              )}

              <p className="prose-text text-[15px] text-ink">{favorite.text?.slice(0, 400)}</p>

              {favorite.sanskrit && (
                <>
                  {showSanskrit === favorite.favorite_id && (
                    <p className="devanagari mt-3 text-[15px] text-ink">{favorite.sanskrit}</p>
                  )}
                  <button
                    type="button"
                    onClick={() => setShowSanskrit(showSanskrit === favorite.favorite_id ? null : favorite.favorite_id)}
                    className="mt-2 text-xs text-ink-soft hover:text-saffron"
                  >
                    {showSanskrit === favorite.favorite_id ? "hide" : "show"} the Sanskrit
                  </button>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
