// A new page fades in over 150 ms (DESIGN_SYSTEM §7.2); the shell around it stays still.
export default function Template({ children }: { children: React.ReactNode }) {
  return <div className="page-enter">{children}</div>;
}
