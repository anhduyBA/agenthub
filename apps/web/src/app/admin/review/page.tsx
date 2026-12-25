"use client";

import { useRef, useState } from "react";
import { RequireRole } from "@/components/require-role";
import { Button, Confirm, LoadError, Loading, Notice, Terms } from "@/components/ui";
import { ApiError, post, RetryKey } from "@/lib/api";
import { money, retention } from "@/lib/format";
import type { Review, Version } from "@/lib/types";
import { useApi } from "@/lib/use-api";

export default function Page() {
  return <RequireRole role="admin"><Queue /></RequireRole>;
}

function Queue() {
  const { data, error, mutate } = useApi<Version[]>("/v1/admin/versions", 15_000);
  const [message, setMessage] = useState("");
  return (
    <>
      <title>Review queue | AgentHub</title>
      <h1>Review queue</h1>
      <p className="mt-2 max-w-2xl text-muted">Oldest submission first. Each decision is final and is recorded with your reason.</p>
      <div role="status" className="mt-6">{message ? <Notice>{message}</Notice> : null}</div>
      <div className="mt-6 space-y-8">
        {data ? (
          data.length
            ? data.map((v) => <Item key={v.version_id} version={v} onDone={(text) => (setMessage(text), mutate())} />)
            : <p className="rounded-md bg-mist p-6">Nothing waiting for review.</p>
        ) : error ? <LoadError error={error} onRetry={() => mutate()} /> : <Loading />}
      </div>
    </>
  );
}

function Item({ version, onDone }: { version: Version; onDone: (message: string) => void }) {
  const { metadata, spec } = version.manifest;
  const plan = spec.pricingPlans[0]!;
  const scopes = spec.connectors.flatMap((c) => c.scopes);
  const [reason, setReason] = useState("");
  const [missing, setMissing] = useState(false);
  const [decision, setDecision] = useState<Review["decision"] | null>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  const retry = useRef(new RetryKey());
  const id = `reason-${version.version_id}`;
  const name = `${metadata.displayName} ${version.version}`;

  function ask(next: Review["decision"]) {
    if (!reason.trim()) {
      setMissing(true);
      box.current?.focus();
      return;
    }
    setDecision(next);
  }

  async function send() {
    const body = { decision, reason: reason.trim() };
    try {
      await post<Review>(`/v1/admin/versions/${version.version_id}/review`, body, retry.current.for(body));
    } catch (error) {
      if (!(error instanceof ApiError) || error.code !== "conflict") throw error;
      setDecision(null);
      return onDone(`${name} was already reviewed by someone else.`);
    }
    setDecision(null);
    onDone(decision === "approved" ? `${name} is approved and listed in the catalog.` : `${name} is rejected.`);
  }

  return (
    <article className="rounded-lg border border-line p-5">
      <h2 className="break-words">{name}</h2>
      <p className="text-muted">{metadata.slug}</p>
      <div className="mt-3">
        <Terms
          rows={[
            ["Price", `${money(plan.amountMinor, plan.currency)} for each successful task`],
            ["Access requested", scopes.length ? scopes.join(", ") : "None"],
            ["Data on the host", `${retention(spec.disclosures.dataRetentionDaysOnHost)}. The developer can read task data.`],
            ["Limits", `${spec.execution.timeoutSeconds} seconds per task, ${spec.execution.maxConcurrentRuns} at a time`],
            ["Digest", <code key="d" className="text-sm break-all">{version.digest}</code>],
          ]}
        />
      </div>
      <details className="mt-3">
        <summary className="py-2 font-medium text-teal">Full manifest</summary>
        <pre className="max-h-96 overflow-auto rounded-md bg-mist p-4 text-sm">{JSON.stringify(version.manifest, null, 2)}</pre>
      </details>
      <label htmlFor={id} className="mt-4 mb-1 block font-medium">Reason *</label>
      <textarea ref={box} id={id} className="field" rows={2} maxLength={500} value={reason} onChange={(e) => (setReason(e.target.value), setMissing(false))} aria-required aria-invalid={missing} aria-describedby={`${id}-note`} />
      <p id={`${id}-note`} className={`mt-1 text-sm ${missing ? "font-medium text-red" : "text-muted"}`}>
        {missing ? "Enter a reason before you decide." : "Say what you checked, or what the developer has to fix."}
      </p>
      <div className="mt-4 flex gap-3">
        <Button onClick={() => ask("approved")}>Approve</Button>
        <Button look="danger" onClick={() => ask("rejected")}>Reject</Button>
      </div>
      {decision ? (
        <Confirm
          title={`${decision === "approved" ? "Approve" : "Reject"} ${name}?`}
          action={decision === "approved" ? "Approve" : "Reject"}
          look={decision === "approved" ? "primary" : "danger"}
          onConfirm={send}
          onClose={() => setDecision(null)}
        >
          <p>{decision === "approved" ? "Renters will see this version in the catalog." : "This version will not be listed. The developer has to submit a new version."}</p>
          <p className="text-muted">Reason: {reason.trim()}</p>
        </Confirm>
      ) : null}
    </article>
  );
}
