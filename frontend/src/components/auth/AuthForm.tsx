"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { login, register } from "@/lib/api";

import { useAuth } from "./AuthProvider";

/** Sign in or sign up. One form, because the fields are nearly the same. */
export function AuthForm({ mode }: { mode: "login" | "register" }) {
  const router = useRouter();
  const { refresh } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const registering = mode === "register";

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (registering) {
        await register(email, password, name || undefined);
      } else {
        await login(email, password);
      }
      await refresh();
      router.push("/");
      router.refresh();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "That did not work.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      {registering && (
        <label className="block">
          <span className="text-sm text-ink-soft">Name (optional)</span>
          <input
            value={name}
            onChange={(event) => setName(event.target.value)}
            autoComplete="name"
            className="mt-1 w-full rounded-lg border border-rule bg-white/70 px-3 py-2 outline-none focus:border-saffron"
          />
        </label>
      )}

      <label className="block">
        <span className="text-sm text-ink-soft">Email</span>
        <input
          type="email"
          required
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          autoComplete="email"
          className="mt-1 w-full rounded-lg border border-rule bg-white/70 px-3 py-2 outline-none focus:border-saffron"
        />
      </label>

      <label className="block">
        <span className="text-sm text-ink-soft">
          Password{registering && <span className="text-ink-soft/70"> — at least 10 characters</span>}
        </span>
        <input
          type="password"
          required
          minLength={registering ? 10 : 1}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          autoComplete={registering ? "new-password" : "current-password"}
          className="mt-1 w-full rounded-lg border border-rule bg-white/70 px-3 py-2 outline-none focus:border-saffron"
        />
      </label>

      {error && (
        <p role="alert" className="rounded border border-saffron/40 bg-saffron-soft px-3 py-2 text-sm">
          {error}
        </p>
      )}

      <button
        type="submit"
        disabled={busy}
        className="w-full rounded-lg bg-saffron px-4 py-2.5 font-medium text-white hover:bg-saffron/90 disabled:opacity-50"
      >
        {busy ? "One moment…" : registering ? "Create account" : "Sign in"}
      </button>

      <p className="text-center text-sm text-ink-soft">
        {registering ? (
          <>Already have an account? <Link href="/auth/login" className="text-saffron hover:underline">Sign in</Link></>
        ) : (
          <>No account yet? <Link href="/auth/register" className="text-saffron hover:underline">Create one</Link></>
        )}
      </p>
    </form>
  );
}
