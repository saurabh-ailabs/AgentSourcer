// Top bar (DESIGN_SYSTEM §4.3): 56 px, page title, primary page action on the right.
export function PageHeader({ title, action }: { title: string; action?: React.ReactNode }) {
  return (
    <header className="sticky top-0 z-10 flex h-14 items-center justify-between gap-4 border-b bg-background px-4 md:px-5 xl:px-6">
      <h1 className="truncate text-xl font-semibold md:text-2xl">{title}</h1>
      {action}
    </header>
  );
}
