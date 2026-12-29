import * as React from "react"
import { cn } from "cn"

// Same look as Input (DESIGN_SYSTEM §9); 16 px text on touch so iOS doesn't zoom.
function Textarea({ className, ...props }: React.ComponentProps<"textarea">) {
  return (
    <textarea
      data-slot="textarea"
      className={cn(
        "w-full rounded-md border border-input bg-surface px-3 py-2 text-sm outline-none placeholder:text-subtle-foreground focus-visible:border-primary focus-visible:ring-3 focus-visible:ring-primary/15 disabled:opacity-50 aria-invalid:border-danger pointer-coarse:text-base",
        className
      )}
      {...props}
    />
  )
}

export { Textarea }
