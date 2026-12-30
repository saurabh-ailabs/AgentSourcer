export { cn } from "cn"

export function initials(name: string) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
}

// Readable per-workspace member ID, e.g. U-0007 (the UUID stays internal).
export function memberId(number: number) {
  return `U-${String(number).padStart(4, "0")}`;
}
