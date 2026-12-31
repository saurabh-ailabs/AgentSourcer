"use client";

import { useId, useState } from "react";
import { useTranslations } from "next-intl";
import {
  DndContext,
  DragOverlay,
  MouseSensor,
  pointerWithin,
  TouchSensor,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
  type DragEndEvent,
  type DropAnimation,
} from "@dnd-kit/core";
import type { Schemas } from "api-client";
import { StageChip } from "@/components/stage-chip";
import { cn } from "@/lib/utils";

type Entry = Schemas["JobCandidate"];
type Stage = Schemas["Job"]["process"]["stages"][number];

// The drop settles with the motion tokens (DESIGN_SYSTEM §7); none with reduced motion.
function settle(): DropAnimation | null {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return null;
  const css = getComputedStyle(document.documentElement);
  return { duration: parseFloat(css.getPropertyValue("--duration-base")), easing: css.getPropertyValue("--ease-standard").trim() };
}

// The job's board: one column per stage. A card is dragged to another column to move the
// candidate there (the stage's default status), by mouse or touch (press and hold, so the board
// still scrolls). Move on each card is the keyboard and tap way (and also picks the status);
// keyboard dragging is left out because dnd-kit scrolls the sideways board instead of moving.
export function JobBoard({
  stages,
  entries,
  canDrag,
  card,
  onDrop,
}: {
  stages: Stage[];
  entries: Entry[];
  canDrag: boolean;
  card: (e: Entry) => React.ReactNode;
  onDrop: (e: Entry, stageId: string) => void;
}) {
  const t = useTranslations("candidates.board");
  const [dragging, setDragging] = useState<Entry | null>(null);
  const [drop, setDrop] = useState<DropAnimation | null>(null);
  const sensors = useSensors(
    useSensor(MouseSensor, { activationConstraint: { distance: 4 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 250, tolerance: 6 } }),
  );
  const id = useId(); // keeps dnd-kit's aria ids the same on server and browser
  const entry = (key: string | number) => entries.find((e) => e.id === key);
  const stageName = (key: string | number | undefined) => stages.find((s) => s.id === key)?.name ?? "";
  const name = (key: string | number) => entry(key)?.candidate.full_name ?? "";

  function onDragEnd({ active, over }: DragEndEvent) {
    setDragging(null);
    const e = entry(active.id);
    if (e && over && over.id !== e.stage_id) onDrop(e, String(over.id));
  }

  return (
    <DndContext
      id={id}
      sensors={sensors}
      collisionDetection={pointerWithin}
      onDragStart={({ active }) => {
        setDrop(settle());
        setDragging(entry(active.id) ?? null);
      }}
      onDragCancel={() => setDragging(null)}
      onDragEnd={onDragEnd}
      accessibility={{
        announcements: {
          onDragStart: ({ active }) => t("pickedUp", { name: name(active.id) }),
          onDragOver: ({ active, over }) => (over ? t("over", { name: name(active.id), stage: stageName(over.id) }) : undefined),
          onDragEnd: ({ active, over }) => (over ? t("dropped", { name: name(active.id), stage: stageName(over.id) }) : t("cancelled", { name: name(active.id) })),
          onDragCancel: ({ active }) => t("cancelled", { name: name(active.id) }),
        },
      }}
    >
      {/* Columns scroll sideways on narrow screens. */}
      <div className="-mx-4 flex snap-x gap-3 overflow-x-auto px-4 pb-2 md:mx-0 md:px-0">
        {stages.map((s) => (
          <Column key={s.id} stage={s} count={entries.filter((e) => e.stage_id === s.id).length} active={!!dragging} empty={t("empty")}>
            {entries
              .filter((e) => e.stage_id === s.id)
              .map((e) => (
                <Card key={e.id} entry={e} disabled={!canDrag} hidden={dragging?.id === e.id}>
                  {card(e)}
                </Card>
              ))}
          </Column>
        ))}
      </div>
      {/* The lifted card follows the pointer: elevation 1 and a 2° tilt (DESIGN_SYSTEM §7). */}
      <DragOverlay dropAnimation={drop}>
        {dragging && <div className="grid rotate-2 cursor-grabbing gap-2 rounded-lg border bg-surface p-3 shadow-1">{card(dragging)}</div>}
      </DragOverlay>
    </DndContext>
  );
}

function Column({ stage, count, active, empty, children }: { stage: Stage; count: number; active: boolean; empty: string; children: React.ReactNode }) {
  const { setNodeRef, isOver } = useDroppable({ id: stage.id });
  return (
    <section
      ref={setNodeRef}
      aria-label={stage.name}
      className={cn(
        "flex w-72 shrink-0 snap-start flex-col gap-2 rounded-lg bg-surface-subtle p-2 transition-shadow duration-(--duration-fast) ease-standard",
        isOver && "ring-2 ring-primary",
      )}
    >
      <h3 className="flex items-center justify-between gap-2 px-1 py-1 text-sm font-medium">
        <StageChip name={stage.name} color={stage.color} />
        <span className="text-sm tabular-nums text-muted-foreground">{count}</span>
      </h3>
      <ul className="grid min-h-16 content-start gap-2">{children}</ul>
      {active && count === 0 && <p className="px-1 pb-1 text-sm text-muted-foreground">{empty}</p>}
    </section>
  );
}

function Card({ entry, disabled, hidden, children }: { entry: Entry; disabled: boolean; hidden: boolean; children: React.ReactNode }) {
  // Pointer listeners only: no tab stop or button role on the card (Move is the keyboard way).
  const { setNodeRef, listeners } = useDraggable({ id: entry.id, disabled });
  return (
    <li
      ref={setNodeRef}
      {...listeners}
      className={cn("relative grid gap-2 rounded-lg border bg-surface p-3", !disabled && "cursor-grab", hidden && "opacity-40")}
    >
      {children}
    </li>
  );
}
