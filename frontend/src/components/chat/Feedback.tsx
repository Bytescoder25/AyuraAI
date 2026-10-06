"use client";

import { useState } from "react";

import { sendFeedback } from "@/lib/api";

/**
 * Next to the answer, carrying its answer_id.
 *
 * The id is what makes a complaint reproducible: the backend logged the question,
 * the passages retrieved and the answer given, so "this is wrong" can be checked
 * rather than argued about.
 */
export function Feedback({ answerId }: { answerId: number | null }) {
  const [sent, setSent] = useState<"good" | "bad" | null>(null);
  const [comment, setComment] = useState("");
  const [showComment, setShowComment] = useState(false);

  if (sent === "good") {
    return <p className="text-sm text-forest">Thank you — noted.</p>;
  }

  return (
    <div className="space-y-2">
      {!sent ? (
        <div className="flex items-center gap-3 text-sm">
          <span className="text-ink-soft">Was this right?</span>
          <button
            type="button"
            onClick={() => { setSent("good"); void sendFeedback(answerId, "good"); }}
            className="rounded border border-rule px-3 py-1 hover:border-forest hover:text-forest"
          >
            Yes
          </button>
          <button
            type="button"
            onClick={() => { setSent("bad"); setShowComment(true); }}
            className="rounded border border-rule px-3 py-1 hover:border-saffron hover:text-saffron"
          >
            No
          </button>
        </div>
      ) : null}

      {showComment && (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            void sendFeedback(answerId, "bad", comment || undefined);
            setShowComment(false);
          }}
          className="space-y-2"
        >
          <label htmlFor="what-was-wrong" className="block text-sm text-ink-soft">
            What was wrong? This becomes a test case, so it cannot come back.
          </label>
          <textarea
            id="what-was-wrong"
            value={comment}
            onChange={(event) => setComment(event.target.value)}
            rows={2}
            className="w-full rounded border border-rule bg-white/70 p-2 text-sm"
            placeholder="e.g. it quoted the wrong verse"
          />
          <button type="submit" className="rounded bg-saffron px-3 py-1 text-sm text-white hover:bg-saffron/90">
            Send
          </button>
        </form>
      )}

      {sent === "bad" && !showComment && <p className="text-sm text-ink-soft">Recorded. Thank you.</p>}
    </div>
  );
}
