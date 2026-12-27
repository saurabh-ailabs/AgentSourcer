import * as React from "react"
import { cn } from "cn"

// DESIGN_SYSTEM §9: 36 px (44 on touch), 16 px text on touch so iOS doesn't zoom.
// Focus: indigo border (≥ 3:1 against the surface) plus a soft ring; the placeholder fades back so
// the example steps aside as soon as the field is in use.
function Input({ className, type, ...props }: React.ComponentProps<"input">) {
  return (
    <input
      type={type}
      data-slot="input"
      className={cn(
        "h-9 w-full min-w-0 rounded-md border border-input bg-surface px-3 text-sm text-foreground transition-[border-color,box-shadow] duration-(--duration-fast) ease-standard outline-none placeholder:text-subtle-foreground placeholder:transition-opacity placeholder:duration-(--duration-fast) hover:border-subtle-foreground focus-visible:border-primary focus-visible:ring-3 focus-visible:ring-primary/15 focus-visible:placeholder:opacity-40 disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-danger aria-invalid:focus-visible:ring-danger/15 pointer-coarse:h-11 pointer-coarse:text-base",
        className
      )}
      {...props}
    />
  )
}

export { Input }
