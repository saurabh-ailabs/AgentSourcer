import { Wordmark } from "@/components/wordmark";

export default function AuthLayout({ children }: LayoutProps<"/">) {
  return (
    <main id="main" className="flex min-h-dvh flex-col items-center px-4 py-12 md:justify-center md:py-16">
      <div className="w-full max-w-sm">
        <div className="mb-8 flex justify-center">
          <Wordmark />
        </div>
        <div className="rounded-lg border bg-surface p-6 md:p-8">{children}</div>
      </div>
    </main>
  );
}
