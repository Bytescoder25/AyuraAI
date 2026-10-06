/**
 * On every screen that gives an answer, not buried on a page nobody opens.
 * The prompt tells the model the same thing: describe what the text says, do not
 * tell a reader what to do about their illness.
 */
export function Disclaimer({ className = "" }: { className?: string }) {
  return (
    <p className={`text-xs leading-relaxed text-ink-soft ${className}`}>
      This describes what a classical text says. It is not medical advice, and not a
      substitute for a qualified practitioner.
    </p>
  );
}
