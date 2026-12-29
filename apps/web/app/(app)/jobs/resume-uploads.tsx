"use client";

import { type Ref, useEffect, useImperativeHandle, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import { CircleAlertIcon, CircleXIcon, Loader2Icon, XIcon } from "lucide-react";
import type { Schemas } from "api-client";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { AddCandidateSheet } from "./add-candidate-sheet";

type Parse = Schemas["ResumeParse"];
type Entry = Schemas["JobCandidate"];
const TYPES: Record<string, string> = {
  pdf: "application/pdf",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  png: "image/png",
  webp: "image/webp",
};
const ACCEPT = [...Object.keys(TYPES).map((x) => `.${x}`), ...new Set(Object.values(TYPES))].join(",");
const MAX_BYTES = 10 * 1024 * 1024;

// Some systems leave File.type empty for .docx, so fall back to the extension.
const mimeOf = (f: File) => (Object.values(TYPES).includes(f.type) ? f.type : TYPES[f.name.split(".").pop()?.toLowerCase() ?? ""]);

async function sha256(file: File) {
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

export type UploadHandle = { pick: () => void; upload: (files: FileList) => void };

// Resume upload on a job (PRD §6.4): the parent opens the picker (on a phone, also the camera)
// or hands over dropped files. Each goes straight to storage, then parses in the background;
// progress streams in (SSE). Clear resumes become candidates and leave this list; only files
// still working, needing a check or failed show, one slim line each.
export function ResumeUploads({ jobId, onAdded, ref }: { jobId: string; onAdded: (e?: Entry) => void; ref: Ref<UploadHandle> }) {
  const t = useTranslations("candidates.upload");
  const c = useTranslations("common");
  const [parses, setParses] = useState<Parse[]>([]);
  const [review, setReview] = useState<Schemas["ParseReview"]>();
  const input = useRef<HTMLInputElement>(null);
  const streams = useRef<EventSource[]>([]);
  const added = useRef(onAdded);
  useEffect(() => {
    added.current = onAdded;
  });

  const merge = (p: Parse) => setParses((all) => (all.some((x) => x.id === p.id) ? all.map((x) => (x.id === p.id ? p : x)) : [p, ...all]));

  useEffect(() => {
    void api.GET("/jobs/{job_id}/resume-parses", { params: { path: { job_id: jobId } } }).then(({ data }) => data && setParses(data));
    const open = streams.current;
    return () => open.forEach((s) => s.close());
  }, [jobId]);

  function follow(ids: string[]) {
    const es = new EventSource(`/api/resume-parses/events?${ids.map((id) => `ids=${id}`).join("&")}`);
    es.onmessage = (ev) => {
      const p = JSON.parse(ev.data) as Parse;
      merge(p);
      if (p.status === "parsed") added.current();
    };
    // The stream ends when every file is done; don't let the browser reconnect.
    es.onerror = () => es.close();
    streams.current.push(es);
  }

  async function upload(list: FileList | File[]) {
    const files = Array.from(list);
    const ok = files.filter((f) => mimeOf(f) && f.size > 0 && f.size <= MAX_BYTES);
    for (const f of files) if (!ok.includes(f)) toast.error(t(f.size > MAX_BYTES ? "tooLarge" : "wrongType", { file: f.name }));
    if (!ok.length) return;
    const body = { files: await Promise.all(ok.map(async (f) => ({ filename: f.name.slice(0, 200), mime_type: mimeOf(f), size_bytes: f.size, sha256: await sha256(f) }))) };
    const { data } = await api.POST("/jobs/{job_id}/resume-uploads", { params: { path: { job_id: jobId } }, body });
    if (!data) return toast.error(t("failed"));
    const now = new Date().toISOString();
    data.forEach((u, i) => merge({ id: u.parse_id, filename: ok[i].name, status: "uploading", error: null, candidate_id: null, candidate_name: null, created_at: now }));
    const sent = await Promise.all(
      data.map(async (u, i) => {
        const put = await fetch(u.upload_url, { method: "PUT", body: ok[i], headers: { "Content-Type": mimeOf(ok[i]) } }).catch(() => null);
        const done = put?.ok && (await api.POST("/resume-parses/{parse_id}/uploaded", { params: { path: { parse_id: u.parse_id } } })).data;
        if (done) merge(done);
        else merge({ id: u.parse_id, filename: ok[i].name, status: "failed", error: "upload_failed", candidate_id: null, candidate_name: null, created_at: now });
        return done ? u.parse_id : null;
      }),
    );
    const ids = sent.filter((x): x is string => x !== null);
    if (ids.length) follow(ids);
  }

  useImperativeHandle(ref, () => ({ pick: () => input.current?.click(), upload: (files) => void upload(files) }));

  async function openReview(p: Parse) {
    const { data } = await api.GET("/resume-parses/{parse_id}", { params: { path: { parse_id: p.id } } });
    if (data) setReview(data);
  }

  async function dismiss(p: Parse) {
    const { response } = await api.DELETE("/resume-parses/{parse_id}", { params: { path: { parse_id: p.id } } });
    if (!response.ok) return toast.error(t("failed"));
    setParses((all) => all.filter((x) => x.id !== p.id));
    toast.success(t("dismissed", { file: p.filename }), {
      duration: 10_000,
      action: {
        label: c("undo"),
        onClick: () => void api.POST("/resume-parses/{parse_id}/restore", { params: { path: { parse_id: p.id } } }).then(({ response: r }) => r.ok && merge(p)),
      },
    });
  }

  const open = parses.filter((p) => p.status !== "parsed");
  return (
    <>
      <input
        ref={input}
        type="file"
        multiple
        accept={ACCEPT}
        className="sr-only"
        tabIndex={-1}
        aria-hidden
        onChange={(e) => {
          if (e.target.files) void upload(e.target.files);
          e.target.value = "";
        }}
      />
      {open.length > 0 && (
        <ul className="grid gap-1" aria-label={t("label")} aria-live="polite">
          {open.map((p) => (
            <ActionLine
              key={p.id}
              icon={<StatusIcon status={p.status} />}
              name={p.filename}
              note={p.status === "failed" ? (t.has(`error.${p.error}`) ? t(`error.${p.error}` as "error.unreadable") : t("error.unreadable")) : t(`status.${p.status}`)}
              onDismiss={p.status === "needs_review" || p.status === "failed" ? () => void dismiss(p) : undefined}
              dismissLabel={t("dismissOf", { file: p.filename })}
            >
              {p.status === "needs_review" && (
                <Button type="button" size="sm" variant="secondary" onClick={() => void openReview(p)}>
                  {t("review")}
                </Button>
              )}
            </ActionLine>
          ))}
        </ul>
      )}
      {review && (
        <AddCandidateSheet
          jobId={jobId}
          review={review}
          onClose={() => setReview(undefined)}
          onAdded={(e) => {
            merge({ ...review, status: "parsed", candidate_id: e.candidate_id, candidate_name: e.candidate.full_name });
            added.current(e);
          }}
        />
      )}
    </>
  );
}

// One slim line above a list: what it is, what it needs, its actions and a dismiss button.
export function ActionLine({
  icon,
  name,
  note,
  children,
  onDismiss,
  dismissLabel,
}: {
  icon: React.ReactNode;
  name: string;
  note: React.ReactNode;
  children?: React.ReactNode;
  onDismiss?: () => void;
  dismissLabel: string;
}) {
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-md bg-surface-subtle py-1 ps-3 pe-1 text-sm">
      {icon}
      <span className="min-w-56 flex-1 py-1.5">
        <span className="font-medium break-words">{name}</span>
        <span className="text-muted-foreground"> · {note}</span>
      </span>
      <span className="ms-auto flex items-center gap-1">
        {children}
        {onDismiss && (
          <Button type="button" size="icon" variant="ghost" aria-label={dismissLabel} onClick={onDismiss}>
            <XIcon aria-hidden />
          </Button>
        )}
      </span>
    </li>
  );
}

function StatusIcon({ status }: { status: Parse["status"] }) {
  if (status === "needs_review") return <CircleAlertIcon className="size-4 shrink-0 text-warning" aria-hidden />;
  if (status === "failed") return <CircleXIcon className="size-4 shrink-0 text-danger" aria-hidden />;
  return <Loader2Icon className="size-4 shrink-0 animate-spin text-muted-foreground motion-reduce:animate-none" aria-hidden />;
}
