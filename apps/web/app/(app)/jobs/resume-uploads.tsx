"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import { CircleAlertIcon, CircleCheckIcon, CircleXIcon, FileUpIcon, Loader2Icon } from "lucide-react";
import type { Schemas } from "api-client";
import { cn } from "cn";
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

// Resume upload on a job (PRD §6.4): drop files or pick them (on a phone, also the camera).
// Each goes straight to storage, then parses in the background; progress streams in (SSE).
// Clear resumes become candidates; the rest wait here for a person to check.
export function ResumeUploads({ jobId, onAdded }: { jobId: string; onAdded: (e?: Entry) => void }) {
  const t = useTranslations("candidates.upload");
  const c = useTranslations("common");
  const [parses, setParses] = useState<Parse[]>([]);
  const [over, setOver] = useState(false);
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

  return (
    <section
      aria-label={t("label")}
      className={cn("grid gap-3 rounded-lg border border-dashed bg-surface p-3 transition-colors duration-(--duration-fast) ease-standard", over && "border-primary bg-primary-soft")}
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        void upload(e.dataTransfer.files);
      }}
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="flex min-w-0 items-center gap-2 text-sm text-muted-foreground">
          <FileUpIcon className="size-4 shrink-0" aria-hidden />
          <span>
            <span className="hidden md:inline">{t("drop")} </span>
            {t("types")}
          </span>
        </p>
        <Button type="button" variant="secondary" onClick={() => input.current?.click()}>
          {t("pick")}
        </Button>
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
      </div>
      {parses.length > 0 && (
        <ul className="grid gap-1" aria-live="polite">
          {parses.map((p) => (
            <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-surface-subtle px-3 py-2">
              <span className="flex min-w-0 items-center gap-2 text-sm">
                <StatusIcon status={p.status} />
                <span className="min-w-0">
                  <span className="block font-medium break-all">{p.filename}</span>
                  <span className="block text-xs text-muted-foreground">
                    {p.status === "parsed" && p.candidate_id ? (
                      <Link href={`/candidates/${p.candidate_id}`} className="hover:underline">
                        {t("status.parsed", { name: p.candidate_name ?? "" })}
                      </Link>
                    ) : p.status === "failed" ? (
                      t.has(`error.${p.error}`) ? t(`error.${p.error}` as "error.unreadable") : t("error.unreadable")
                    ) : (
                      t(`status.${p.status}`)
                    )}
                  </span>
                </span>
              </span>
              {(p.status === "needs_review" || p.status === "failed") && (
                <span className="flex gap-1">
                  {p.status === "needs_review" && (
                    <Button type="button" size="sm" onClick={() => void openReview(p)}>
                      {t("review")}
                    </Button>
                  )}
                  <Button type="button" size="sm" variant="ghost" onClick={() => void dismiss(p)}>
                    {t("dismiss")}
                  </Button>
                </span>
              )}
            </li>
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
    </section>
  );
}

function StatusIcon({ status }: { status: Parse["status"] }) {
  if (status === "parsed") return <CircleCheckIcon className="size-4 shrink-0 text-success" aria-hidden />;
  if (status === "needs_review") return <CircleAlertIcon className="size-4 shrink-0 text-warning" aria-hidden />;
  if (status === "failed") return <CircleXIcon className="size-4 shrink-0 text-danger" aria-hidden />;
  return <Loader2Icon className="size-4 shrink-0 animate-spin text-muted-foreground motion-reduce:animate-none" aria-hidden />;
}
