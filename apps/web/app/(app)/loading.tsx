import { useTranslations } from "next-intl";

// While the next page loads: its top bar and a few cards, so a click always shows a response.
// The shapes appear only after 200 ms, so fast pages don't flicker (DESIGN_SYSTEM §8.1).
export default function Loading() {
  const t = useTranslations("common");
  return (
    <div role="status" aria-live="polite">
      <span className="sr-only">{t("loading")}</span>
      <div className="flex h-14 items-center border-b px-4 md:px-5 xl:px-6">
        <div className="skeleton h-6 w-48" />
      </div>
      <div className="mx-auto grid w-full max-w-5xl gap-4 p-4 md:p-5 xl:p-6">
        <div className="skeleton h-11 w-full max-w-md" />
        <div className="grid gap-3 md:grid-cols-2">
          {Array.from({ length: 6 }, (_, i) => (
            <div key={i} className="skeleton h-28" />
          ))}
        </div>
      </div>
    </div>
  );
}
