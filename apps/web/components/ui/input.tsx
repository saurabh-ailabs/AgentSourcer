import * as React from "react"
import { cn } from "cn"

// DESIGN_SYSTEM §9: 36 px (44 on touch), 16 px text on touch so iOS doesn't zoom.
function Input({ className, type, ...props }: React.ComponentProps<"input">) {
  return (
    <input
      type={type}
      data-slot="input"
      className={cn(
        "h-9 w-full min-w-0 rounded-md border border-input bg-surface px-3 text-sm text-foreground transition-colors duration-(--duration-instant) ease-standard placeholder:text-subtle-foreground disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-danger pointer-coarse:h-11 pointer-coarse:text-base",
        className
      )}
      {...props}
    />
  )
}

export { Input }
