import { AuthForm } from "@/components/auth/AuthForm";

export const metadata = { title: "Create an account" };

export default function RegisterPage() {
  return (
    <div className="mx-auto max-w-sm px-4 py-16">
      <h1 className="prose-text mb-2 text-2xl">Create an account</h1>
      <p className="mb-6 text-sm text-ink-soft">
        So your conversations and starred passages are here next time. Nothing else is
        collected.
      </p>
      <AuthForm mode="register" />
    </div>
  );
}
