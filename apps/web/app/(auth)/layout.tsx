import { Wordmark } from "@/components/wordmark";

export default function AuthLayout({ children }: LayoutProps<"/">) {
  return (
    <main id="main" className="relative isolate flex min-h-dvh flex-col items-center bg-surface-subtle px-4 py-10 md:justify-center md:py-16">
      <div className="bg-grid pointer-events-none absolute inset-0 -z-10" aria-hidden />
      <div className="w-full max-w-sm animate-in fade-in-0 slide-in-from-bottom-1 duration-(--duration-slow) ease-standard">
        <div className="mb-8 flex justify-center">
          <Wordmark />
        </div>
        <div className="rounded-xl border bg-surface p-6 shadow-2 md:p-8">{children}</div>
      </div>
    </main>
  );
}
