"use client";

import Link from "next/link";
import { RequireRole } from "@/components/require-role";
import { ButtonLink } from "@/components/ui";
import { dateTime } from "@/lib/format";
import { type RunNote, useHistory } from "@/lib/history";
import { isActive } from "@/lib/run";
import { STATE_LABEL } from "@/lib/run-text";
import type { Run } from "@/lib/types";
import { useApi } from "@/lib/use-api";

export default function Page() {
  return <RequireRole role="end_user"><Tasks /></RequireRole>;
}

function Tasks() {
  const { rentals, runs } = useHistory();
  return (
    <>
      <title>My tasks | AgentHub</title>
      <h1>My tasks</h1>
      <p className="mt-2 max-w-2xl text-muted">Shows the rentals and tasks you started in this browser.</p>
      {rentals.length || runs.length ? (
        <>
          {rentals.length ? <section className="mt-10">
            <h2 className="mb-3">Rented agents</h2>
            <ul className="border-t border-line">
              {rentals.map((r) => (
                <li key={r.rental_id} className="flex flex-wrap items-center justify-between gap-3 border-b border-line py-3">
                  <span><strong className="font-semibold">{r.name}</strong><span className="block text-sm text-muted">Rented {dateTime(r.at)}</span></span>
                  <ButtonLink look="secondary" href={`/rentals/${r.rental_id}/new-task`}>New task</ButtonLink>
                </li>
              ))}
            </ul>
          </section> : null}
          <section className="mt-10">
            <h2 className="mb-3">Tasks</h2>
            {runs.length ? <ul className="border-t border-line">{runs.map((run) => <TaskRow key={run.run_id} note={run} />)}</ul>
              : <p className="text-muted">You have not submitted a task yet. Start one from a rented agent above.</p>}
          </section>
        </>
      ) : (
        <div className="mt-8 rounded-md bg-mist p-6">
          <p className="mb-4">You have not rented an agent yet.</p>
          <ButtonLink href="/catalog">Browse the catalog</ButtonLink>
        </div>
      )}
    </>
  );
}

function TaskRow({ note }: { note: RunNote }) {
  const { data, error } = useApi<Run>(`/v1/runs/${note.run_id}`, (run) => !run || isActive(run.state) ? 15_000 : 0);
  return (
    <li className="border-b border-line">
      <Link href={`/tasks/${note.run_id}`} className="flex flex-wrap items-center justify-between gap-3 px-2 py-3 hover:bg-mist">
        <span><strong className="font-semibold">{note.name}</strong><span className="block text-sm text-muted">Submitted {dateTime(note.at)}</span></span>
        <span className="font-medium">{data ? STATE_LABEL[data.state] : error ? "Status unavailable" : "Loading…"}</span>
      </Link>
    </li>
  );
}
