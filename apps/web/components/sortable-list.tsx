"use client";

import { useId } from "react";
import { useTranslations } from "next-intl";
import {
  closestCenter,
  DndContext,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
  type Modifier,
} from "@dnd-kit/core";
import { arrayMove, SortableContext, sortableKeyboardCoordinates, verticalListSortingStrategy } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";

// Lists move up and down only.
const verticalOnly: Modifier = ({ transform }) => ({ ...transform, x: 0 });

// A vertical list reordered by dragging a handle: mouse, touch or keyboard. Only the handle
// starts a drag (it needs `touch-none`), so the page still scrolls on touch. Screens also
// offer up/down buttons as the tap alternative.
export function SortableList<T extends { key: string }>({
  items,
  nameOf,
  onReorder,
  children,
}: {
  items: T[];
  nameOf: (item: T) => string;
  onReorder: (items: T[]) => void;
  children: React.ReactNode;
}) {
  const t = useTranslations("processes");
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 4 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );
  const name = (id: string | number) => {
    const item = items.find((i) => i.key === id);
    return item ? nameOf(item) : "";
  };
  const at = (id: string | number | undefined) => ({
    position: items.findIndex((i) => i.key === id) + 1,
    total: items.length,
  });

  // A React id keeps dnd-kit's generated aria ids the same on server and browser.
  const id = useId();

  function onDragEnd({ active, over }: DragEndEvent) {
    if (!over || active.id === over.id) return;
    const from = items.findIndex((i) => i.key === active.id);
    const to = items.findIndex((i) => i.key === over.id);
    onReorder(arrayMove(items, from, to));
  }

  return (
    <DndContext
      id={id}
      sensors={sensors}
      collisionDetection={closestCenter}
      modifiers={[verticalOnly]}
      onDragEnd={onDragEnd}
      accessibility={{
        screenReaderInstructions: { draggable: t("dragHelp") },
        announcements: {
          onDragStart: ({ active }) => t("pickedUp", { name: name(active.id) }),
          onDragOver: ({ active, over }) => (over ? t("movedOver", { name: name(active.id), ...at(over.id) }) : undefined),
          onDragEnd: ({ active, over }) => (over ? t("dropped", { name: name(active.id), ...at(over.id) }) : undefined),
          onDragCancel: ({ active }) => t("cancelled", { name: name(active.id) }),
        },
      }}
    >
      <SortableContext items={items.map((i) => i.key)} strategy={verticalListSortingStrategy}>
        {children}
      </SortableContext>
    </DndContext>
  );
}

// Transform style for a row being dragged.
export function dragStyle(transform: Parameters<typeof CSS.Transform.toString>[0], transition: string | undefined) {
  return { transform: CSS.Transform.toString(transform), transition };
}
