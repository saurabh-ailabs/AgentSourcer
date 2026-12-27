import { CircleAlertIcon, Loader2Icon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

// Label above, hint below, error under the field linked by aria-describedby (DESIGN_SYSTEM §8.4, §9).
export function Field({
  id,
  label,
  hint,
  error,
  aside,
  ...input
}: React.ComponentProps<"input"> & {
  id: string;
  label: string;
  hint?: string;
  error?: string;
  aside?: React.ReactNode;
}) {
  const described = error ? `${id}-error` : hint ? `${id}-hint` : undefined;
  return (
    <div className="grid gap-1.5">
      <div className="flex items-center justify-between gap-2">
        <Label htmlFor={id}>{label}</Label>
        {aside}
      </div>
      <Input id={id} aria-invalid={!!error} aria-describedby={described} {...input} />
      {error ? (
        <p id={`${id}-error`} className="flex items-center gap-1.5 text-small text-danger">
          <CircleAlertIcon className="size-4" aria-hidden />
          {error}
        </p>
      ) : hint ? (
        <p id={`${id}-hint`} className="text-small text-muted-foreground">
          {hint}
        </p>
      ) : null}
    </div>
  );
}

export function FormError({ message }: { message?: string }) {
  if (!message) return null;
  return (
    <p role="alert" className="flex items-center gap-2 rounded-md bg-danger-soft px-3 py-2 text-sm text-danger">
      <CircleAlertIcon className="size-4 shrink-0" aria-hidden />
      {message}
    </p>
  );
}

// Spinner inside the button, label stays, disabled while pending (DESIGN_SYSTEM §8.1).
export function SubmitButton({ pending, children }: { pending: boolean; children: React.ReactNode }) {
  return (
    <Button type="submit" size="lg" className="w-full" disabled={pending}>
      {pending && <Loader2Icon className="animate-spin" aria-hidden />}
      {children}
    </Button>
  );
}
