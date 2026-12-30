"use client";

import { useEffect, useState } from "react";

type Tip = { text: string; x: number; y: number; below: boolean };

// The cut-off text element under `node`, if its text doesn't fit.
function clipped(node: EventTarget | null): HTMLElement | null {
  let el = node instanceof HTMLElement ? node : null;
  for (let i = 0; el && i < 4; i++, el = el.parentElement) {
    if (getComputedStyle(el).textOverflow === "ellipsis") {
      return el.scrollWidth > el.clientWidth + 1 ? el : null;
    }
  }
  return null;
}

/**
 * App-wide: hovering or focusing any text cut off with "…" shows it in full, so no component
 * has to opt in. Screen readers already get the full text, so the tip is hidden from them.
 */
export function OverflowTooltip() {
  const [tip, setTip] = useState<Tip | null>(null);

  useEffect(() => {
    let timer: number | undefined;
    const hide = () => {
      window.clearTimeout(timer);
      setTip(null);
    };
    const show = (e: Event) => {
      if (e instanceof PointerEvent && e.pointerType !== "mouse") return;
      const el = clipped(e.target);
      window.clearTimeout(timer);
      if (!el) return setTip(null);
      timer = window.setTimeout(() => {
        const r = el.getBoundingClientRect();
        const below = r.top < 48;
        // Keep a full-width tip (20rem) inside the window.
        const x = Math.max(8, Math.min(r.left, window.innerWidth - 328));
        setTip({ text: el.textContent?.trim() ?? "", x, y: below ? r.bottom + 6 : r.top - 6, below });
      }, 300);
    };
    document.addEventListener("pointerover", show);
    document.addEventListener("focusin", show);
    document.addEventListener("pointerdown", hide);
    document.addEventListener("focusout", hide);
    window.addEventListener("scroll", hide, true);
    return () => {
      hide();
      document.removeEventListener("pointerover", show);
      document.removeEventListener("focusin", show);
      document.removeEventListener("pointerdown", hide);
      document.removeEventListener("focusout", hide);
      window.removeEventListener("scroll", hide, true);
    };
  }, []);

  if (!tip?.text) return null;
  return (
    <div
      aria-hidden
      style={{ left: tip.x, top: tip.y }}
      className={`pointer-events-none fixed z-60 w-max max-w-[min(20rem,calc(100vw-1rem))] rounded-md bg-foreground px-3 py-1.5 text-xs break-words text-background shadow-2 animate-in fade-in-0 ${tip.below ? "" : "-translate-y-full"}`}
    >
      {tip.text}
    </div>
  );
}
