import * as React from "react"
import { ChevronDownIcon } from "lucide-react"
import { cn } from "cn"

// Native select styled like Input (DESIGN_SYSTEM §9): the platform picker on phones, full keyboard
// support everywhere, no extra dependency.
function Select({ className, children, ...props }: React.ComponentProps<"select">) {
  return (
    <div className="relative">
      <select
        data-slot="select"
        className={cn(
          "h-9 w-full min-w-0 appearance-none rounded-md border border-input bg-surface ps-3 pe-9 text-sm text-foreground transition-[border-color,box-shadow] duration-(--duration-fast) ease-standard outline-none hover:border-subtle-foreground focus-visible:border-primary focus-visible:ring-3 focus-visible:ring-primary/15 disabled:cursor-not-allowed disabled:opacity-50 pointer-coarse:h-11 pointer-coarse:text-base",
          className
        )}
        {...props}
      >
        {children}
      </select>
      <ChevronDownIcon className="pointer-events-none absolute top-1/2 right-3 size-4 -translate-y-1/2 text-subtle-foreground" aria-hidden />
    </div>
  )
}

export { Select }
