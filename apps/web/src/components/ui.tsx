"use client";

import Link from "next/link";
import { type ComponentProps, type ReactNode, useId, useLayoutEffect, useRef, useState } from "react";
import { ApiError, errorText } from "@/lib/api";

const BASE =
  "inline-flex items-center justify-center rounded-md px-4 py-2.5 font-semibold transition-colors disabled:cursor-not-allowed disabled:bg-line disabled:text-muted disabled:border-line";
const LOOK = {
  primary: "bg-teal text-white hover:bg-pine",
  secondary: "border border-teal text-pine hover:bg-mist",
  danger: "bg-red text-white hover:bg-[#84251f]",
};
type Look = keyof typeof LOOK;

export function Button({ look = "primary", className = "", ...props }: ComponentProps<"button"> & { look?: Look }) {
  return <button type="button" {...props} className={`${BASE} ${LOOK[look]} ${className}`} />;
}

export function ButtonLink({ look = "primary", className = "", ...props }: ComponentProps<typeof Link> & { look?: Look }) {
  return <Link {...props} className={`${BASE} ${LOOK[look]} ${className}`} />;
}

const TONE = {
  info: "border-teal bg-mist",
  warn: "border-amber bg-amber-wash",
  error: "border-red bg-red-wash",
};
export function Notice({ tone = "info", children }: { tone?: keyof typeof TONE; children: ReactNode }) {
  return (
    <div role={tone === "error" ? "alert" : undefined} className={`border-l-4 px-4 py-3 ${TONE[tone]}`}>
      {children}
    </div>
  );
}

export function NotFound({ what, back = "/catalog", backText = "Back to catalog" }: { what: string; back?: string; backText?: string }) {
  return (
    <div className="py-12">
      <h1>{what}</h1>
      <p className="mt-2 mb-6 text-muted">It may have been removed, or it belongs to another account.</p>
      <ButtonLink href={back}>{backText}</ButtonLink>
    </div>
  );
}

export function LoadError({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  // 422 ở đây là mã trên địa chỉ trang sai định dạng.
  if (error instanceof ApiError && [404, 422].includes(error.status)) return <NotFound what="Not found" />;
  return (
    <Notice tone="error">
      <p>{errorText(error)}</p>
      <Button look="secondary" className="mt-3" onClick={onRetry}>Retry</Button>
    </Notice>
  );
}

export function Loading({ rows = 3 }: { rows?: number }) {
  return (
    <div role="status" className="space-y-3">
      <span className="sr-only">Loading</span>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="h-20 rounded-md bg-mist motion-safe:animate-pulse" />
      ))}
    </div>
  );
}

export function Online({ online }: { online: boolean }) {
  return (
    <span className={`inline-flex items-center gap-2 font-medium ${online ? "text-teal" : "text-muted"}`}>
      <span aria-hidden className={`size-2.5 rounded-full ${online ? "bg-teal" : "border-2 border-muted"}`} />
      {online ? "Online" : "Offline"}
    </span>
  );
}

export function Copy({ text, what }: { text: string; what: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setState("copied");
    } catch {
      setState("failed"); // Trang http không phải localhost không có clipboard.
    }
    setTimeout(() => setState("idle"), 2000);
  }
  return (
    <button type="button" onClick={copy} aria-label={`Copy ${what}`} className="shrink-0 rounded px-2 py-1 text-sm font-medium text-teal underline underline-offset-4 hover:text-pine">
      <span aria-live="polite">{state === "copied" ? "Copied" : state === "failed" ? "Select and copy" : "Copy"}</span>
    </button>
  );
}

export function Terms({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="divide-y divide-line">
      {rows.map(([name, value]) => (
        <div key={name} className="grid gap-x-4 py-2.5 sm:grid-cols-[10rem_1fr]">
          <dt className="text-muted">{name}</dt>
          <dd className="min-w-0 break-words">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Dialog({ title, onClose, busy = false, children }: { title: string; onClose: () => void; busy?: boolean; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useLayoutEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-labelledby={id}
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) onClose();
      }}
      className="m-auto w-[min(32rem,calc(100vw-2rem))] rounded-lg p-6 text-ink"
    >
      <h2 id={id} className="mb-3">{title}</h2>
      {children}
    </dialog>
  );
}

/** Hỏi lại trước việc không hoàn tác; nút mang tên hành động. */
export function Confirm({ title, action, look = "primary", onConfirm, onClose, children }: {
  title: string;
  action: string;
  look?: Look;
  onConfirm: () => Promise<void>;
  onClose: () => void;
  children: ReactNode;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  async function run() {
    setBusy(true);
    setError(null);
    try {
      await onConfirm();
    } catch (caught) {
      setError(caught);
      setBusy(false);
    }
  }
  return (
    <Dialog title={title} onClose={onClose} busy={busy}>
      <div className="space-y-4">
        {children}
        {error ? <Notice tone="error">{errorText(error)}</Notice> : null}
        <div className="flex flex-wrap justify-end gap-3">
          <Button look="secondary" onClick={onClose} disabled={busy}>Go back</Button>
          <Button look={look} onClick={run} disabled={busy}>{busy ? "Sending…" : action}</Button>
        </div>
      </div>
    </Dialog>
  );
}
