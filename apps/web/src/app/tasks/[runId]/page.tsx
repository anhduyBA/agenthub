"use client";

import { useParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Output } from "@/components/output";
import { RequireRole } from "@/components/require-role";
import { placeOf, Route } from "@/components/route";
import { Button, ButtonLink, Confirm, Copy, LoadError, Loading, Notice, Terms } from "@/components/ui";
import { ApiError, post, RetryKey } from "@/lib/api";
import { clock, money } from "@/lib/format";
import { useHistory } from "@/lib/history";
import { cancellation, chargedMinor } from "@/lib/receipt";
import { isActive, watchRun } from "@/lib/run";
import { headline, STATE_LABEL } from "@/lib/run-text";
import type { LedgerEntry, Rental, Run } from "@/lib/types";
import { useApi } from "@/lib/use-api";

export default function Page() {
  const { runId } = useParams<{ runId: string }>();
  return <RequireRole role="end_user"><Task key={runId} runId={runId} /></RequireRole>;
}

function useRun(runId: string) {
  const [events, setEvents] = useState<Run[]>([]);
  const [connected, setConnected] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const abort = new AbortController();
    setEvents([]);
    setError(null);
    watchRun(runId, (run) => setEvents((old) => [...old, run]), setConnected, abort.signal).catch(setError);
    return () => abort.abort();
  }, [runId, attempt]);
  return { events, run: events.at(-1), connected, error, retry: () => setAttempt((n) => n + 1) };
}

function Task({ runId }: { runId: string }) {
  const { events, run, connected, error, retry } = useRun(runId);
  const note = useHistory().runs.find((r) => r.run_id === runId);
  const { data: rental, error: rentalError, mutate: reloadRental } = useApi<Rental>(run ? `/v1/rentals/${run.rental_id}` : null);
  const done = !!run && !isActive(run.state);
  const { data: ledger, error: ledgerError, mutate: reloadLedger } = useApi<LedgerEntry[]>(done ? `/v1/ledger?run_id=${encodeURIComponent(runId)}` : null);
  const [cancelling, setCancelling] = useState(false);
  const cancelKey = useRef(new RetryKey());

  if (error) return <LoadError error={error} onRetry={retry} />;
  if (!run) return connected ? <Loading /> : <Notice tone="warn">Reconnecting…</Notice>;

  async function cancel() {
    try {
      await post(`/v1/runs/${encodeURIComponent(runId)}/cancel`, {}, cancelKey.current.for({}));
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 409) throw new ApiError(409, "", "The task already finished, so it cannot be cancelled.");
      throw caught;
    }
    setCancelling(false); // Trạng thái mới tới qua SSE.
  }

  return (
    <>
      <title>{`${STATE_LABEL[run.state]} | AgentHub`}</title>
      <p className="text-muted">{note?.name ?? "Task"}</p>
      <h1 aria-live="polite">{headline(run)}</h1>
      <p className="mt-2 text-lg">
        <Charge run={run} ledger={ledger} failed={!!ledgerError} rental={rental} />
      </p>
      <div className="mt-8"><Route developer="Developer's machine" online={!["unavailable", "interrupted"].includes(run.state)} at={placeOf(run.state)} /></div>
      {!connected && !done ? <div className="mt-4"><Notice tone="warn">Reconnecting…</Notice></div> : null}

      {run.state === "running" ? <Progress run={run} /> : null}
      {run.output ? (
        <section className="mt-10">
          <div className="mb-2 flex items-center justify-between"><h2>Result</h2><Copy text={JSON.stringify(run.output, null, 2)} what="result as JSON" /></div>
          <Output value={run.output} />
          <p className="mt-3 text-sm text-muted">AgentHub checked the format against what the developer published. Check the content before you rely on it.</p>
        </section>
      ) : null}

      <div className="mt-10 grid gap-10 lg:grid-cols-2">
        {ledger?.length ? <Receipt ledger={ledger} /> : null}
        {done && !ledger?.length && (ledgerError || ledger?.length === 0) ? (
          <Notice tone="warn">Receipt unavailable. <Button look="secondary" onClick={() => reloadLedger()}>Retry</Button></Notice>
        ) : null}
        <Log events={events} />
      </div>

      <div className="mt-10 flex flex-wrap gap-3">
        {done ? (
          <>
            <ButtonLink href={`/rentals/${run.rental_id}/new-task`}>{run.state === "succeeded" ? "New task" : "Try again"}</ButtonLink>
            <ButtonLink look="secondary" href="/tasks">Back to my tasks</ButtonLink>
          </>
        ) : !rental && rentalError ? (
          <LoadError error={rentalError} onRetry={() => reloadRental()} />
        ) : <Button look="danger" disabled={!rental} onClick={() => setCancelling(true)}>{rental ? "Cancel task" : "Loading cancellation terms…"}</Button>}
      </div>
      <p className="mt-8 text-sm text-muted">Task ID <code className="break-all">{runId}</code> <Copy text={runId} what="task ID" /></p>

      {cancelling && !done && rental ? (
        <Confirm title="Cancel this task?" action="Cancel task" look="danger" onConfirm={cancel} onClose={() => setCancelling(false)}>
          <p>The agent stops and you will not get a result.</p>
          <p>{cancellation(rental)}</p>
        </Confirm>
      ) : null}
    </>
  );
}

/** Số tiền đã thu lấy từ sổ cái, không suy từ giá: huỷ muộn có thể chỉ thu một phần. */
function Charge({ run, ledger, failed, rental }: { run: Run; ledger?: LedgerEntry[]; failed: boolean; rental?: Rental }) {
  if (run.payment_status === "captured") {
    const charged = ledger && chargedMinor(ledger);
    if (charged) return `You were charged ${money(charged.amount, charged.currency)}.`;
    return failed || ledger ? "You were charged. The receipt could not be loaded." : "Loading your receipt…";
  }
  if (run.payment_status === "released") return "You were not charged.";
  if (run.payment_status === "declined") return "Your payment was declined. You were not charged.";
  if (run.payment_status === "pending") return "Your payment is pending.";
  if (!rental) return "Your payment is on hold.";
  return `${money(rental.price.amountMinor, rental.price.currency)} is on hold. ${cancellation(rental)}`;
}

function Progress({ run }: { run: Run }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  return (
    <div className="mt-6">
      <div className="mb-1 flex justify-between gap-4">
        <span>{run.progress?.message ?? "Working"}</span>
        {run.started_at ? <span>{clock(now - Date.parse(run.started_at))}</span> : null}
      </div>
      <progress aria-label="Task progress" className="bar" max={100} value={run.progress?.percent ?? 0} />
    </div>
  );
}

const ENTRY = { hold: "Held", release: "Hold released", capture: "Charged" };
const ACCOUNT: Record<string, string> = { developer: "To the developer", platform: "AgentHub fee", payer: "Back to you" };

function Receipt({ ledger }: { ledger: LedgerEntry[] }) {
  const rows = ledger.flatMap((entry): [string, string][] => {
    const credits = entry.postings.filter((p) => p.side === "credit");
    const sum = chargedMinor([entry])?.amount ?? credits.reduce((n, p) => n + p.amount_minor, 0);
    const split = entry.kind === "capture" ? credits : [];
    return [
      [ENTRY[entry.kind], money(sum, entry.currency)],
      ...split.map((p): [string, string] => [ACCOUNT[p.account] ?? p.account, money(p.amount_minor, entry.currency)]),
    ];
  });
  return (
    <section>
      <h2 className="mb-2">Receipt</h2>
      <Terms rows={rows} />
      <p className="mt-2 text-sm text-muted">Simulated payment. No real money moved.</p>
    </section>
  );
}

function Log({ events }: { events: Run[] }) {
  return (
    <section>
      <h2 className="mb-2">Progress log</h2>
      <ol className="divide-y divide-line">
        {events.map((e, i) => (
          <li key={i} className="py-2.5">
            {STATE_LABEL[e.state]}
            {e.state === "running" && e.progress ? <span className="text-muted">, {e.progress.percent}%{e.progress.message ? ` ${e.progress.message}` : ""}</span> : null}
          </li>
        ))}
      </ol>
    </section>
  );
}
