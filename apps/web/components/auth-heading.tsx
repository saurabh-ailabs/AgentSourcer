// Centred card header: optional mark (icon or workspace tile), small eyebrow, title, one line of context.
export function AuthHeading({
  title,
  body,
  eyebrow,
  mark,
  children,
}: {
  title: string;
  body?: React.ReactNode;
  eyebrow?: string;
  mark?: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <div className="mb-7 flex flex-col items-center gap-2 text-center">
      {mark && <div className="mb-2">{mark}</div>}
      {eyebrow && <p className="text-small text-muted-foreground">{eyebrow}</p>}
      <h1 className="text-2xl font-semibold tracking-tight text-balance">{title}</h1>
      {body && <p className="text-sm text-pretty text-muted-foreground">{body}</p>}
      {children}
    </div>
  );
}

// A quiet 48 px tile for icons on the auth screens (check your email, bad link…).
export function AuthMark({ children }: { children: React.ReactNode }) {
  return (
    <span className="flex size-12 items-center justify-center rounded-lg border bg-surface-subtle text-primary-text [&_svg]:size-6" aria-hidden>
      {children}
    </span>
  );
}
