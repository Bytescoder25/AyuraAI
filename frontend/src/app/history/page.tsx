"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { useAuth } from "@/components/auth/AuthProvider";
import { forgetSession, getHistory, getSession, type Message, type Session } from "@/lib/api";

export default function HistoryPage() {
  const { user, loading } = useAuth();
  const [sessions, setSessions] = useState<Session[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!user) return;
    getHistory().then(setSessions).catch((failure) => setError(String(failure.message)));
  }, [user]);

  if (loading) return <p className="p-10 text-center text-ink-soft">One moment…</p>;

  if (!user) {
    return (
      <div className="mx-auto max-w-md px-4 py-20 text-center">
        <h1 className="prose-text text-2xl">Your conversations</h1>
        <p className="mt-3 text-ink-soft">
          Sign in to keep what you have asked. Without an account nothing is stored.
        </p>
        <Link href="/auth/login" className="mt-6 inline-block rounded-lg bg-saffron px-4 py-2 text-white hover:bg-saffron/90">
          Sign in
        </Link>
      </div>
    );
  }

  async function show(uuid: string) {
    if (open === uuid) { setOpen(null); return; }
    setOpen(uuid);
    const detail = await getSession(uuid);
    setMessages(detail.messages);
  }

  async function forget(uuid: string) {
    await forgetSession(uuid);
    setSessions((was) => was.filter((s) => s.session_uuid !== uuid));
    if (open === uuid) setOpen(null);
  }

  return (
    <div className="mx-auto max-w-3xl px-4 py-10">
      <h1 className="prose-text mb-6 text-3xl">Your conversations</h1>
      {error && <p className="mb-4 text-sm text-saffron">{error}</p>}

      {sessions.length === 0 ? (
        <p className="text-ink-soft">
          Nothing yet. <Link href="/" className="text-saffron hover:underline">Ask something</Link> and it will be kept here.
        </p>
      ) : (
        <ul className="space-y-3">
          {sessions.map((session) => (
            <li key={session.session_uuid} className="rounded-lg border border-rule bg-white/60">
              <div className="flex items-center gap-3 p-4">
                <button type="button" onClick={() => void show(session.session_uuid)} className="flex-1 text-left">
                  <p className="prose-text text-ink">{session.title ?? "Untitled"}</p>
                  <p className="mt-0.5 text-xs text-ink-soft">
                    {new Date(session.updated_at).toLocaleDateString()} · {session.messages} messages
                  </p>
                </button>
                <button
                  type="button"
                  onClick={() => void forget(session.session_uuid)}
                  className="text-xs text-ink-soft hover:text-saffron"
                  aria-label={`Forget ${session.title ?? "this conversation"}`}
                >
                  Forget
                </button>
              </div>

              {open === session.session_uuid && (
                <div className="space-y-3 border-t border-rule p-4">
                  {messages.map((message, index) => (
                    <div key={index} className={message.role === "user" ? "" : "rounded bg-parchment/60 p-3"}>
                      <p className="mb-1 text-xs uppercase tracking-wide text-ink-soft">
                        {message.role === "user" ? "You" : "The text"}
                      </p>
                      <p className="prose-text text-[15px] text-ink">{message.content}</p>
                      {message.citations.length > 0 && (
                        <p className="mt-2 text-xs text-ink-soft">{message.citations.join(" · ")}</p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
