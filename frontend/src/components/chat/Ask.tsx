"use client";

import { useRef, useState } from "react";

import { askStreaming, type Passage } from "@/lib/api";

import { AnswerText } from "./AnswerText";
import { Feedback } from "./Feedback";
import { PassageCard } from "./PassageCard";

const SAMPLES = [
  "how is fever treated in the first stage?",
  "what does the text say about ghee?",
  "which foods should not be eaten together?",
  "what is the daily routine for good health?",
];

type State = "idle" | "searching" | "writing" | "done" | "error";

export function Ask({ compact = false }: { compact?: boolean }) {
  const [question, setQuestion] = useState("");
  const [asked, setAsked] = useState("");
  const [state, setState] = useState<State>("idle");
  const [answer, setAnswer] = useState("");
  const [passages, setPassages] = useState<Passage[]>([]);
  const [terms, setTerms] = useState<string[]>([]);
  const [answerId, setAnswerId] = useState<number | null>(null);
  const [sessionUuid, setSessionUuid] = useState<string | null>(null);
  const [error, setError] = useState("");
  const answerRef = useRef<HTMLDivElement>(null);

  async function ask(text: string) {
    const trimmed = text.trim();
    if (trimmed.length < 3 || state === "searching" || state === "writing") return;

    setAsked(trimmed);
    setQuestion(trimmed);
    setState("searching");
    setAnswer("");
    setPassages([]);
    setTerms([]);
    setAnswerId(null);
    setError("");

    try {
      for await (const item of askStreaming(trimmed, sessionUuid)) {
        if (item.event === "passages") {
          setPassages(item.data.passages);
          setTerms(item.data.matched_terms);
          setState("writing");
        } else if (item.event === "token") {
          setAnswer((sofar) => sofar + item.data.text);
        } else if (item.event === "done") {
          setAnswer(item.data.answer);   // the text after citations were repaired
          setAnswerId(item.data.answer_id);
          setState("done");
        } else if (item.event === "error") {
          setError(item.data.detail);
          setState("error");
        }
      }
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Something went wrong.");
      setState("error");
    }
  }

  const busy = state === "searching" || state === "writing";

  return (
    <div className="space-y-6">
      <form
        onSubmit={(event) => { event.preventDefault(); void ask(question); }}
        className="flex flex-col gap-2 sm:flex-row"
      >
        <input
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          placeholder="Ask about fever, digestion, daily routine…"
          aria-label="Your question"
          className="flex-1 rounded-lg border border-rule bg-white/70 px-4 py-3 text-[15px] outline-none placeholder:text-ink-soft/60 focus:border-saffron"
        />
        <button
          type="submit"
          disabled={busy || question.trim().length < 3}
          className="rounded-lg bg-saffron px-5 py-3 font-medium text-white transition hover:bg-saffron/90 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {busy ? "Reading…" : "Ask"}
        </button>
      </form>

      {state === "idle" && !compact && (
        <div className="flex flex-wrap gap-2">
          {SAMPLES.map((sample) => (
            <button
              key={sample}
              type="button"
              onClick={() => void ask(sample)}
              className="rounded-full border border-rule bg-white/50 px-3 py-1.5 text-sm text-ink-soft hover:border-saffron hover:text-saffron"
            >
              {sample}
            </button>
          ))}
        </div>
      )}

      {asked && state !== "idle" && (
        <section ref={answerRef} className="space-y-5">
          <h2 className="prose-text text-lg text-ink-soft">{asked}</h2>

          {terms.length > 0 && (
            // Why these passages came back. "chyawanprash" reaching
            // "chyavanaprasha" is worth showing rather than hiding.
            <p className="text-sm text-ink-soft">
              searched the text for{" "}
              {terms.map((term) => (
                <span key={term} className="mx-0.5 rounded bg-forest-soft px-1.5 py-0.5 text-forest">
                  {term}
                </span>
              ))}
            </p>
          )}

          {state === "searching" && (
            <p className="animate-pulse text-ink-soft">Looking through 3,137 passages…</p>
          )}

          {answer && (
            <div className="rounded-xl border border-rule bg-white/70 p-5 shadow-sm">
              <AnswerText text={answer} passages={passages} />
              {state === "writing" && <span className="ml-0.5 inline-block h-4 w-2 animate-pulse bg-saffron align-middle" />}
              {state === "done" && (
                <div className="mt-5 border-t border-rule pt-4">
                  <Feedback answerId={answerId} />
                </div>
              )}
            </div>
          )}

          {state === "error" && (
            <p className="rounded-lg border border-saffron/40 bg-saffron-soft p-4 text-sm text-ink">{error}</p>
          )}

          {passages.length > 0 && (
            <section className="space-y-3">
              <h3 className="text-sm font-medium text-ink-soft">
                The passages this came from ({passages.length})
              </h3>
              {passages.map((passage) => (
                <PassageCard key={passage.chunk_id} passage={passage} />
              ))}
            </section>
          )}
        </section>
      )}
    </div>
  );
}
