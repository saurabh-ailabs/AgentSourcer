export function AuthHeading({ title, body }: { title: string; body?: string }) {
  return (
    <div className="mb-6 grid gap-1.5">
      <h1 className="text-xl font-semibold">{title}</h1>
      {body && <p className="text-sm text-muted-foreground">{body}</p>}
    </div>
  );
}
