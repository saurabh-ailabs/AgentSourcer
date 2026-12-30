import type { Schemas } from "api-client";

type Theme = Schemas["PublicPage"]["theme_key"];

// The workspace's brand theme on its public page (DESIGN_SYSTEM §2.7). Inside the app the
// theme sits on <html>; here it sits on this wrapper, as visitors have no session.
// shortcut: brand dark-mode tokens key off html.dark[data-brand], so a dark-mode visitor gets
// the default brand's dark colours; move data-brand to <html> when careers gets its own layout root.
export function CareersShell({ theme, embed, children }: { theme: Theme; embed: boolean; children: React.ReactNode }) {
  return (
    <div data-brand={theme ?? undefined} className={embed ? "bg-background text-foreground" : "min-h-dvh bg-surface-subtle text-foreground"}>
      <main id="main" className={embed ? "p-4" : "mx-auto w-full max-w-4xl px-4 py-8 md:px-6 md:py-12"}>
        {children}
      </main>
    </div>
  );
}

