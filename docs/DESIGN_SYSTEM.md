# Smart Source — Design System

| Field | Value |
|---|---|
| Status | Draft v0.1, for review |
| Date | 2026-12-27 |
| Based on | [PRD.md](PRD.md) §12 (UX, device support), [ARCHITECTURE.md](ARCHITECTURE.md) §3 (Tailwind + shadcn/ui, dnd-kit, Recharts, next-intl) |
| Direction (decided) | **Calm & precise** base (dense, quiet, one accent at a time) with **warm & friendly** touches where they make the experience better · **5 brand themes** picked by the tenant admin, default **Indigo & Teal** (§2.7) · light/dark **follows the device** with a personal override · no reference product |
| Tools | Build from this document; impeccable and ui-ux-pro-max skills to critique and refine · Playwright screenshots at 390/820/1440 px · Figma (one file, "Smart Source") only for confusing or rejected screens · dataviz method (chart palette validated with its script, §10) |

Product: a multi-tenant AI sourcing tool with a light ATS, used all day by recruiters on desktop, and on phone and iPad for reviews and quick actions. Key screens: Home ("My work"), Jobs list, Job page (Overview · Pipeline · Sourcing · Candidates · Dashboard · Activity), Sourcing results, Candidate profile, Events, Process editor, Talent Bank search, Dashboards, Settings, public Careers page.

---

## 1. Principles

1. **Calm by default.** Neutral surfaces, one accent per view, colour only where it carries meaning (an action, a status, AI). Dense information, generous only where people decide (sourcing results, candidate profile).
2. **Warm where it helps.** Friendly empty states with a small illustration and a next step; humane microcopy; softer corners than a pure "tool"; a quiet celebration when a candidate is hired. Never at the cost of density in tables and boards.
3. **The action colour acts, the AI colour thinks.** Action colour (indigo in the default theme) = the user's actions, selection, focus, links. AI colour (teal in the default theme) = the AI: sourcing, match scores, AI explanations, "why" panels, always with the sparkle icon. The action→AI gradient appears **only** on AI moments (the "Source candidates" button, a running sourcing run, the AI badge).
4. **Explain, don't decorate.** Every AI output has a visible "why" (PRD §12). Evidence over adjectives.
5. **Fast-feeling.** Skeletons that match the final layout, optimistic updates with undo, motion under 300 ms.
6. **Same product on every screen.** Phone, iPad and desktop get every feature (PRD §12.1); layouts change, capabilities don't.

---

## 2. Colour

All colours are CSS variables (§13). Hex values are the source of truth; Tailwind scales named for reference.

### 2.1 Neutrals (warm grey, Tailwind "stone")
| Token | Light | Dark | Use |
|---|---|---|---|
| `bg` | `#FAFAF9` | `#0C0A09` | App background |
| `surface` | `#FFFFFF` | `#1C1917` | Cards, tables, panels, sheets |
| `surface-subtle` | `#F5F5F4` | `#292524` | Hover rows, table header, inset areas, selected nav |
| `surface-raised` | `#FFFFFF` | `#292524` | Popovers, dropdowns, dialogs (dark mode uses lighter surface instead of shadow) |
| `border` | `#E7E5E4` | `#2E2A27` | Dividers, card outlines (decorative) |
| `border-control` | `#948D87` | `#78716C` | Input, select, checkbox outlines (≥ 3:1, WCAG 1.4.11) |
| `text` | `#1C1917` | `#FAFAF9` | Primary text |
| `text-muted` | `#57534E` | `#A8A29E` | Secondary text, labels |
| `text-subtle` | `#78716C` | `#A8A29E` | Hints, timestamps, placeholders |

### 2.2 Brand (default theme: Indigo & Teal; other themes in §2.7)
| Token | Light | Dark | Use |
|---|---|---|---|
| `primary` | `#4F46E5` (indigo-600) | `#4F46E5` | Primary buttons (white text), active states |
| `primary-hover` | `#4338CA` | `#6366F1` | Hover |
| `primary-text` | `#4F46E5` | `#818CF8` | Links, selected text, icons on surface |
| `primary-soft` | `#EEF2FF` | `#1E1B4B` | Selected row, active tab background, focus halo |
| `ai` | `#0F766E` (teal-700) | `#2DD4BF` (teal-400) | AI text, icons, score labels |
| `ai-fill` | `#0F766E` | `#0F766E` | Teal buttons/badges with white text |
| `ai-soft` | `#F0FDFA` | `#042F2E` | AI explanation panels, "why" boxes |
| `ai-gradient` | `linear-gradient(135deg, #4F46E5, #0D9488)` | same | AI moments only (§1.3). White text on it, never body text over the teal end. |
| `focus-ring` | `#4F46E5` | `#818CF8` | 2 px ring + 2 px offset |

Teal-600 (`#0D9488`) is **never** used for text on light surfaces (3.74:1). Use teal-700.

### 2.3 Status (reserved; always with an icon and a label, never colour alone)
| Status | Light text / icon | Light soft bg | Dark text / icon | Dark soft bg |
|---|---|---|---|---|
| Success | `#15803D` | `#F0FDF4` | `#4ADE80` | `#052E16` |
| Warning | `#B45309` | `#FFFBEB` | `#FBBF24` | `#451A03` |
| Danger | `#DC2626` | `#FEF2F2` | `#F87171` | `#450A0A` |
| Info | `#4F46E5` (primary) | `#EEF2FF` | `#818CF8` | `#1E1B4B` |

Success green and AI teal sit close in hue: success always shows ✓ + a word ("Hired", "Completed"); AI always shows the sparkle icon.

### 2.4 Match score bands (sourcing results, candidate profile)
| Score | Label | Colour |
|---|---|---|
| 80–100 | Strong match | `ai` (teal) |
| 60–79 | Good match | `primary-text` (indigo) |
| 40–59 | Partial match | Warning |
| 0–39 | Weak match | `text-subtle` |

Must-have coverage chips: **Present** ✓ success · **Partial** ◐ warning · **Missing** ✕ `text-subtle` · **Unverified** ⚠ warning outline (SOURCING_AI_SPEC §7.4).

### 2.5 Stage colours (user picks one per stage, PRD §6.3)
Eight options, each a soft background + strong text pair: **Slate, Indigo, Teal, Sky, Violet, Pink, Orange, Lime**. Light: text = the 700 step (800 for Orange and Lime), background = the 100 step. Dark: text = the 300 step, background = the 950 step. A unit test checks every pair is ≥ 4.5:1 in both themes.

### 2.6 Measured contrast (WCAG 2.1)
| Pair | Ratio | Pass |
|---|---|---|
| `text` on `bg` (both themes) | 16.7 | AAA |
| `text-muted` on white / dark muted on `surface` | 7.6 / 6.9 | AAA |
| `text-subtle` on white / on `bg` | 4.8 / 4.6 | AA |
| White on `primary` | 6.3 | AA |
| White on `ai-fill` | 5.5 | AA |
| Dark `primary-text` / dark `ai` on `surface` | 5.9 / 9.4 | AA / AAA |
| Status text (light: 5.0 / 5.0 / 4.8 · dark: 10.0 / 10.5 / 6.3) | ≥ 4.8 | AA |
| `border-control` on white / dark on `surface` | 3.3 / 3.7 | 1.4.11 |

### 2.7 Brand themes (tenant setting)
- The **tenant admin** picks one theme for the whole tenant (all users, all devices, and the careers page). **No selection = Indigo & Teal.** The admin can change it at any time; it takes effect on the next page load and is recorded in the audit log. Users cannot choose a brand theme; they only choose light / dark / follow device.
- A theme changes **only** these tokens: `primary`, `primary-hover`, `primary-text`, `primary-soft`, `primary-foreground`, `ai`, `ai-fill`, `ai-soft`, `ai-gradient`, `focus-ring`. Neutrals, status colours (§2.3), score-band logic (§2.4), stage colours (§2.5) and the chart palette (§10) are the **same in every theme**, so meaning never changes between tenants.
- Green, red and amber are never brand colours (they mean success, danger, warning). No custom colours for now.

| Theme (`theme_key`) | Light: primary / hover / soft | Light: AI | Dark: button (text on it) | Dark: primary-text | Dark: AI | Dark: primary-soft |
|---|---|---|---|---|---|---|
| **Indigo & Teal** (`indigo`, default) | `#4F46E5` / `#4338CA` / `#EEF2FF` | `#0F766E` | `#4F46E5` (white) | `#818CF8` | `#2DD4BF` | `#1E1B4B` |
| **Ocean** (`ocean`) | `#2563EB` / `#1D4ED8` / `#EFF6FF` | `#0E7490` | `#2563EB` (white) | `#60A5FA` | `#22D3EE` | `#172554` |
| **Violet & Sky** (`violet`) | `#7C3AED` / `#6D28D9` / `#F5F3FF` | `#0369A1` | `#7C3AED` (white) | `#A78BFA` | `#38BDF8` | `#2E1065` |
| **Graphite** (`graphite`) | `#292524` / `#1C1917` / `#F5F5F4` | `#0F766E` | `#E7E5E4` (`#1C1917`) | `#E7E5E4` | `#2DD4BF` | `#292524` |
| **Plum** (`plum`) | `#A21CAF` / `#86198F` / `#FDF4FF` | `#0E7490` | `#A21CAF` (white) | `#E879F9` | `#22D3EE` | `#4A044E` |

`ai-fill` = the light AI colour in both modes (white text on it). `ai-soft`: light = the AI hue's 50 step, dark = its 950 step. `ai-gradient` = 135° from the light primary to the AI hue's 600 step. `focus-ring` = primary (light) / primary-text (dark).

Measured contrast for every theme (WCAG 2.1, all ≥ 4.5:1):

| Theme | Text on button | Primary on white | Primary on soft | AI on white | Dark primary-text on surface | Dark AI on surface | Dark primary-text on soft |
|---|---|---|---|---|---|---|---|
| Indigo & Teal | 6.3 | 6.3 | 5.6 | 5.5 | 5.9 | 9.4 | 5.4 |
| Ocean | 5.2 | 5.2 | 4.8 | 5.4 | 6.9 | 9.7 | 5.8 |
| Violet & Sky | 5.7 | 5.7 | 5.2 | 5.9 | 6.4 | 8.2 | 5.6 |
| Graphite | 15.2 (dark 13.9) | 15.2 | 13.9 | 5.5 | 13.9 | 9.4 | 12.1 |
| Plum | 6.3 | 6.3 | 5.9 | 5.4 | 7.1 | 9.7 | 6.0 |

---

## 3. Typography

| Role | Font | Notes |
|---|---|---|
| UI and content | **Inter** (variable, via `next/font`) | Neutral, very legible at small sizes; tabular figures (`font-variant-numeric: tabular-nums`) in tables, scores, counts |
| Hindi content | Noto Sans Devanagari | Fallback in the font stack |
| Arabic content | Noto Sans Arabic | Fallback in the font stack; RTL (§12) |
| Code, IDs, boolean search strings | Geist Mono | Only where text must be copied exactly |

Stack: `Inter, "Noto Sans Devanagari", "Noto Sans Arabic", system-ui, sans-serif`.

| Token | Size / line height | Weight | Use |
|---|---|---|---|
| `display` | 30 / 36 | 600 | Hero numbers on dashboards; careers page title |
| `h1` | 24 / 32 | 600 | Page titles |
| `h2` | 20 / 28 | 600 | Section titles |
| `h3` | 16 / 24 | 600 | Card titles, panel headers |
| `body` | 14 / 20 | 400 | Default UI text (desktop and tablet) |
| `body-strong` | 14 / 20 | 500 | Names in lists, table primary column |
| `small` | 13 / 18 | 400 | Secondary lines, table cells in dense mode |
| `caption` | 12 / 16 | 500 | Labels, chips, timestamps (never smaller than 12) |

- **Phone:** body stays 14, but **every text input is 16 px** (stops iOS zooming on focus).
- Sentence case everywhere ("Source candidates", not "Source Candidates"). No ALL CAPS except 12 px overlines with +0.04em tracking.
- Max line length for reading text (JD, AI explanations): 72 characters.

---

## 4. Space and layout

### 4.1 Spacing scale (4 px grid)
`0, 2, 4, 6, 8, 12, 16, 20, 24, 32, 40, 48, 64`. Component padding: compact 8/12, default 12/16, roomy 16/24. Gap between cards 16 (phone 12). Page padding 24 desktop, 20 tablet, 16 phone.

### 4.2 Breakpoints (PRD §12.1)
| Name | Width | Layout |
|---|---|---|
| Phone | 360–767 | Bottom tab bar (Home, Jobs, Candidates, Events, More); single column; tables become card lists; filters and actions in bottom sheets; Kanban one stage at a time with swipe |
| Tablet | 768–1279 | Collapsible sidebar (icons 64 px ↔ 240 px); two-column where useful; tables with fewer columns |
| Desktop | ≥ 1280 | Full sidebar 240 px; top bar 56 px; list + detail split views; full tables |

### 4.3 App shell
- **Sidebar:** Home · Jobs · Events · Candidates · Processes · Dashboards · Settings; workspace (tenant) switcher on top for agency mode; user menu (theme: System / Light / Dark) at the bottom.
- **Top bar:** page title + breadcrumb, global search (⌘/Ctrl+K command palette), notifications bell, primary page action on the right.
- **Content widths:** forms 720 max; reading panels 840; tables and boards full width.
- **Split view (desktop):** list on the left (min 360), detail panel on the right (min 480), resizable; on tablet the detail opens as a right sheet; on phone as a full page.
- **Touch:** on `pointer: coarse`, every target ≥ 44 × 44 px (row height 44, icon buttons 44). On `pointer: fine`, dense rows 40 px and icon buttons 32 px with a 44 px hit area preserved by padding where they sit at a list edge.

---

## 5. Shape and depth

| Token | Value | Use |
|---|---|---|
| `radius-sm` | 6 px | Chips, badges, small buttons, checkboxes |
| `radius-md` | 8 px | Buttons, inputs, selects, menu items |
| `radius-lg` | 12 px | Cards, table containers, Kanban cards, popovers |
| `radius-xl` | 16 px | Dialogs, sheets (top corners only for bottom sheets) |
| `radius-full` | 9999 px | Avatars, score rings, toggle switches, pills |

| Elevation | Light | Dark |
|---|---|---|
| 0 Flat | border only | border only |
| 1 Card hover / dragging card | `0 1px 2px rgb(28 25 23 / 0.06), 0 1px 3px rgb(28 25 23 / 0.10)` | `surface-subtle` + border |
| 2 Popover / dropdown | `0 4px 12px rgb(28 25 23 / 0.10)` | `surface-raised` + border |
| 3 Dialog / sheet | `0 12px 32px rgb(28 25 23 / 0.16)` | `surface-raised` + border + overlay `rgb(0 0 0 / 0.6)` |

Overlay in light: `rgb(28 25 23 / 0.4)`. Z-index scale: base 0 · sticky 10 · dropdown 20 · sheet 30 · dialog 40 · toast 50 · tooltip 60.

---

## 6. Icons, imagery, illustration

- **Icons:** Lucide (shadcn default). 16 px in dense UI, 20 px in navigation and buttons with text, 24 px in empty states. Stroke 1.75. Icon-only buttons always have an accessible label and a tooltip.
- **AI icon:** Lucide `Sparkles`, coloured `ai`. Used on every AI-produced element and nowhere else.
- **Source badges:** small monochrome platform marks (GitHub, Stack Overflow, ORCID, job boards) + "Bank" badge; 16 px, `text-muted`.
- **Avatars:** initials on a stage-palette soft background, picked by a hash of the person's id (never by name, gender or other attribute); photos are not shown in sourcing results or scoring views (SOURCING_AI_SPEC §8.1).
- **Illustrations (warm touch):** simple line drawings, 2 colours (indigo + teal) on `surface-subtle`, used only in empty states, onboarding and the careers page. Max 160 px tall in-app. No stock photos, no mascots.
- **Logo:** not decided (name is temporary). Until then, a text wordmark in `h3` weight 600 with the `ai-gradient` dot.

---

## 7. Motion

### 7.1 Tokens
| Token | Duration | Easing | Use |
|---|---|---|---|
| `instant` | 100 ms | `cubic-bezier(0.2, 0, 0, 1)` | Hover, press, toggle, checkbox |
| `fast` | 150 ms | same | Tooltip, fade, tab underline, chip add/remove |
| `base` | 200 ms | same | Dropdown, popover, accordion, Kanban card settle |
| `slow` | 300 ms | `cubic-bezier(0.2, 0, 0, 1)` in / `cubic-bezier(0.4, 0, 1, 1)` out | Sheets, dialogs, side panels |
| `celebrate` | 600 ms | `cubic-bezier(0.34, 1.56, 0.64, 1)` | Hired moment, score count-up |

Enter = ease-out (`standard`), exit = ease-in and ~25% shorter. Nothing in the app UI runs longer than 300 ms except `celebrate`.

### 7.2 Patterns
| Moment | Motion |
|---|---|
| Page change | Content fades in 150 ms (no slide); shell never moves |
| Dropdown / popover | Fade + scale from 0.97, origin at trigger, 200 ms |
| Dialog | Fade + scale 0.97 → 1, overlay fade, 300 ms |
| Sheet | Slides from its edge (right on desktop/tablet, bottom on phone), 300 ms; bottom sheet can be dragged down to close |
| Sourcing results streaming in | Each new row fades + rises 4 px, 150 ms, stagger 30 ms (max 10 rows per batch) |
| Running sourcing run | Progress stepper; active step has a slow `ai-gradient` shimmer on its border (2 s loop) |
| Kanban drag | Card lifts to elevation 1 + 2° tilt; drop settles 200 ms; other cards reflow 200 ms (dnd-kit) |
| Accept candidate | Row checkmark draws 300 ms, row then collapses 200 ms; undo toast appears |
| Match score | Ring and number count up once on first view, 600 ms; not on re-render |
| Hired | Small confetti burst from the card (once, 600 ms, max 24 particles, indigo/teal) |
| Toast | Slides up 8 px + fade, 200 ms; auto-dismiss 5 s (undo toasts 10 s, matching PRD §7.5) |

### 7.3 Reduced motion
With `prefers-reduced-motion: reduce`: no movement, scaling, tilt, shimmer or confetti; only opacity fades ≤ 150 ms; score shows its final value immediately; skeletons are static (no shimmer).

---

## 8. Loading, feedback, empty and error states

### 8.1 Loading
| Situation | Pattern |
|---|---|
| Page or panel data | **Skeleton** shaped like the final layout (table: header + 8 rows; Kanban: 3 cards per column; profile: header + 3 blocks). Shown only if loading takes > 200 ms; once shown, stays ≥ 300 ms to avoid flicker. Shimmer: `surface-subtle` → `border` → `surface-subtle`, 1.5 s linear loop. |
| Button action < 1 s | Spinner inside the button (16 px), label stays, button keeps its width, disabled while pending |
| Known progress (imports, bulk parse, sourcing run) | Progress bar or step list with counts ("Scored 34 of 85") — never a spinner for > 2 s work |
| Background work | Small status chip in the top bar ("Sourcing… 2") + notification when done (PRD §12) |
| Infinite lists | Load the next page 600 px before the end; skeleton rows at the bottom |

### 8.2 Optimistic updates and undo
Stage moves, tags, ratings, accept/reject: update the UI immediately, send in the background, roll back with an error toast on failure. Destructive and bulk actions show an **Undo** toast for 10 s instead of a confirmation dialog — except when credits are spent (PRD §12: confirm first) or when data is permanently deleted (typed confirmation).

### 8.3 Empty states (warm touch)
Illustration (§6) + one-line title + one-sentence explanation + one primary action. Examples: "No jobs yet — Create your first job and we'll find candidates for it." · "No candidates in this stage — Drag candidates here, or move them from the list." Filtered-empty states say which filters hide results and offer "Clear filters".

### 8.4 Errors
Inline under the field for validation (red text + icon, linked with `aria-describedby`). Page-level: a panel with what happened, what to do, and a Retry button — no stack traces, no codes unless "Show details". Partial failures (a connector failed during sourcing) are a warning banner inside the results, not an error page (PRD §13 graceful degradation).

---

## 9. Components

Built on **shadcn/ui** (Radix) and restyled with these tokens. Only the variants listed here exist.

| Component | Spec |
|---|---|
| **Button** | Variants: `primary` (indigo), `secondary` (surface + `border-control`), `ghost`, `destructive`, `ai` (gradient, white text, sparkle icon; only for "Source candidates", "Find more", "Run deep review"). Sizes: `sm` 32, `md` 36, `lg` 44 (phone default 44). Radius `md`. One primary per view. |
| **Input / Select / Combobox / Textarea** | Height 36 (44 on touch), radius `md`, `border-control`, focus ring; label above, hint below; 16 px text on phone. |
| **Chip / Tag** | Radius `sm`, 24 px high (32 on touch), removable with an ✕ that has its own 44 px hit area on touch. |
| **Badge** | Status (§2.3), stage (§2.5), source, AI. Icon + text, caption size. |
| **Score ring** | 40 px (list) / 64 px (profile), 4 px stroke, band colour (§2.4), number in the centre (tabular), label next to it ("Strong match"). |
| **Coverage chips** | One per must-have with state icon (§2.4); tap or hover shows the evidence quote. |
| **Sourcing results layout (decided)** | Desktop: ranked **list** (full width) by default; selecting a candidate opens the **split review** (list 420 px left, detail panel right with "Why this match", must-haves with evidence quotes, concerns, timeline, sticky Accept / Reject / Save to bank). Tablet: the detail opens as a right sheet. Phone: stacked cards; the detail opens as a full page. |
| **Candidate row (sourcing results)** | Avatar · name + headline · score ring · one-line "why" (teal sparkle) · coverage chips · source badges · freshness · actions (Accept / Reject / More). Phone: card with the same order, actions in a bottom bar. |
| **Kanban card** | Radius `lg`, 12 px padding, name, current title, score, days in stage, owner avatar; drag handle on the whole card; "Move to…" menu button (tap alternative). |
| **Table** | Sticky header on `surface-subtle`, row hover, checkbox column for bulk select, column picker, sortable headers with icons; becomes a card list on phone. |
| **Sheet** | Right (desktop/tablet, 480–640 wide) or bottom (phone, max 90% height, drag handle). Used for filters, candidate quick view, forms. |
| **Dialog** | Only for confirmations that spend credits or delete data, and short forms. Max width 520. |
| **Toast** | Bottom-right on desktop, bottom-centre above the tab bar on phone; with Undo where relevant (sonner). |
| **Command palette** | ⌘/Ctrl+K: search jobs, candidates, events, and run actions. On phone: search icon in the top bar. |
| **Tabs** | Underline style, indigo indicator; scrollable on phone. |
| **Stepper (sourcing progress)** | Vertical steps: Bank → External → Dedupe → Score → Ready, with counts; active step uses the AI shimmer (§7.2). |
| **Filter bar** | One row above lists: search, filter chips, "More filters" sheet, saved views menu; on phone a single "Filters (3)" button opening a bottom sheet. |
| **Stat tile** | Label (caption), value (`display`, tabular), change vs. previous period with arrow + text. |
| **Empty state / Skeleton / Progress / Tooltip / Avatar / Breadcrumb** | As §6–§8. Tooltips never hold information that isn't also reachable by tap. |
| **Long text** | Wrap names and detail lines; don't cut them off. Cut text to one line with "…" only where wrapping breaks the layout (navigation, chips, pickers, page titles). Any text cut off with "…" shows in full on hover or keyboard focus, app-wide (`OverflowTooltip`); nothing opts in. |

---

## 10. Data visualisation (dashboards, PRD §11)

Method: the dataviz procedure (form first, colour last, validated palette, thin marks, hover layer, accessibility). Recharts implements it.

### 10.1 Categorical palette (validated with `validate_palette.js`)
| Slot | Hue | Light (on `#FFFFFF`) | Dark (on `#1C1917`) |
|---|---|---|---|
| 1 | Indigo | `#4F46E5` | `#6366F1` |
| 2 | Teal | `#0D9488` | `#0D9488` |
| 3 | Orange | `#F97316` | `#EA580C` |
| 4 | Pink | `#DB2777` | `#EC4899` |
| 5 | Sky | `#0EA5E9` | `#0EA5E9` |
| 6 | Lime | `#65A30D` | `#65A30D` |
| 7 | Violet | `#8B5CF6` | `#8B5CF6` |
| Other | Stone | `#A8A29E` | `#78716C` |

Validator results: light — all hard checks pass (worst adjacent CVD ΔE 12.5, normal-vision ΔE 19.9); WARN: orange and sky are below 3:1 on white, so **charts using slots 3 or 5 must show direct labels or the table view** (relief rule). Dark — all checks pass (worst adjacent CVD ΔE 13.2, normal-vision 16.2). All-pairs charts (scatter, small multiples) use **at most slots 1–3** (pass all-pairs in both modes); more series fold into "Other" or facet.

### 10.2 Rules
- Hues assigned in slot order and **follow the entity** (a source keeps its colour when filters change).
- Sequential (e.g. time-in-stage heatmap): one hue, indigo light → dark. Diverging: not needed so far.
- Status colours (§2.3) are never used as series colours.
- Funnels (stage conversion): centred horizontal bars in a single hue (indigo), each width **to scale** with its count, joined by a tapered connector in a light tint of the same hue. Every step shows its count and % of the first step; every connector shows the % that moved on. The biggest drop gets `warning-soft` fill plus an icon and words (never colour alone). Never a decorative shape whose widths are not to scale.
- Donut (share of a whole): only when parts add up to one total and there are ≤ 8 slices (more fold into "Other"). Total in the centre; the legend carries each share as text. Never for comparing totals across groups (use bars).
- Histogram (distribution, e.g. match scores): equal-width bins separated only by the 2 px surface gap, a named band under the axis when bands mean something.
- One y-axis only. Gridlines `border`, axis text `text-subtle` 12 px, values in text colours (never series colour).
- Every chart: hover tooltip, legend for ≥ 2 series (direct labels when ≤ 4), and a "View as table" toggle.

---

## 11. Content and voice

- **Plain, direct, friendly.** Short sentences, second person, verbs first: "Source candidates", "Move to Interview", "Add to job".
- **Explain AI honestly:** "Matched 4 of 5 must-haves" not "Perfect candidate". Show evidence, not hype.
- **Numbers over adjectives:** "34 candidates found, 12 from your bank".
- **No blame in errors:** "We couldn't reach GitHub. Your bank results are ready; try external sources again in a minute."
- **Celebrate lightly:** "Priya was hired for Backend Engineer 🎉" — the only place an emoji appears.
- **Dates:** relative when recent ("3 days ago"), absolute with tenant timezone on hover/tap.
- Sentence case; no exclamation marks except celebrations; avoid jargon ("pipeline entry" → "candidate in this job").

---

## 12. Accessibility and international content

- WCAG 2.1 AA (PRD §12): contrast per §2.6; focus visible on every interactive element (2 px `focus-ring` + 2 px offset); full keyboard support; Radix primitives for correct roles; skip-to-content link.
- Never colour alone: status, coverage and score bands always carry an icon and text.
- Drag-and-drop always has a keyboard and tap alternative ("Move to…").
- Screen readers: live region announces sourcing progress milestones and toast messages; score ring has `aria-label="Match score 82, strong match"`.
- **RTL and scripts:** candidate content (names, resumes, notes) is rendered with `dir="auto"`; layout uses logical CSS properties (`ms-*`, `me-*`, `ps-*`, `pe-*`) so the UI can mirror when an RTL UI language is added. Devanagari and Arabic use the Noto fallbacks (§3).
- `prefers-reduced-motion` (§7.3) and `forced-colors` respected (borders stay visible; charts expose texture or table view).

---

## 13. Theming implementation

- **Light/dark follows the device** by default: `next-themes` with `attribute="class"`, `defaultTheme="system"`, `enableSystem`. User override (System / Light / Dark) in the user menu, stored per user.
- **Brand theme** (§2.7): the server renders `<html data-brand="<theme_key>">` from the tenant setting (no attribute = default), so the first paint already has the right colours. Each theme is one `[data-brand="…"]` block (plus its `.dark` variant) overriding only the brand tokens.
- Tokens live as CSS variables in `apps/web/app/globals.css` (`:root` and `.dark`), exposed to Tailwind v4 via `@theme inline`.
- **shadcn variable mapping:** `--background`=`bg`, `--foreground`=`text`, `--card`/`--popover`=`surface`/`surface-raised`, `--primary`=`primary`, `--secondary`=`surface-subtle`, `--muted`=`surface-subtle`, `--muted-foreground`=`text-muted`, `--accent`=`surface-subtle` (shadcn's "accent" is a hover background, **not** teal), `--destructive`=danger, `--border`=`border`, `--input`=`border-control`, `--ring`=`focus-ring`, `--chart-1..5`=chart slots 1–5. Extra tokens: `--ai`, `--ai-fill`, `--ai-soft`, `--ai-gradient`, `--success`, `--warning`, `--info` (+ `-soft`), `--text-subtle`.
- No hard-coded colours, sizes, radii or durations in components: everything references a token. Lint check: no hex values outside `globals.css` and chart config.

---

## 14. How this is verified

| Check | Tool |
|---|---|
| Token contrast pairs (§2.6, §2.7) and stage colour pairs (§2.5) ≥ thresholds for **every brand theme in light and dark** | Unit test over the token file |
| Chart palette passes the dataviz validator in light and dark | `validate_palette.js` in CI |
| No hex values or raw durations outside tokens | ESLint / stylelint rule |
| Key flows render and work at 390 px, 820 px, 1440 px in light and dark | Playwright screenshots + interactions (default theme); one screenshot per other brand theme of the job page and sourcing results |
| Automated accessibility (contrast, roles, labels, focus) | `@axe-core/playwright` on every key page |
| Reduced motion: no transforms or shimmer | Playwright with `reducedMotion: 'reduce'` |
| Visual direction matches this document | The user reviews the built screens; Playwright screenshots of a screen on request; Figma design first only for screens that are confusing or that the user rejects |
