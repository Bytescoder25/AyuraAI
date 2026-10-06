import { AuthForm } from "@/components/auth/AuthForm";

export const metadata = { title: "Sign in" };

export default function LoginPage() {
  return (
    <div className="mx-auto max-w-sm px-4 py-16">
      <h1 className="prose-text mb-2 text-2xl">Sign in</h1>
      <p className="mb-6 text-sm text-ink-soft">
        An account keeps your conversations and the passages you star. Reading and asking
        work without one.
      </p>
      <AuthForm mode="login" />
    </div>
  );
}
