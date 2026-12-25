"use client";

import { useParams, useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { Route } from "@/components/route";
import { Button, ButtonLink, LoadError, Loading, NotFound, Notice, Online, Terms } from "@/components/ui";
import { ApiError, errorText, post, RetryKey } from "@/lib/api";
import { money, retention } from "@/lib/format";
import { remember } from "@/lib/history";
import { session } from "@/lib/session";
import { useHydrated } from "@/lib/storage";
import type { Listing, Rental } from "@/lib/types";
import { useApi } from "@/lib/use-api";

export default function AgentPage() {
  const user = session.use()?.account.user_id;
  const { agentId } = useParams<{ agentId: string }>();
  const { data: agent, error, mutate } = useApi<Listing>(`/v1/agents/${encodeURIComponent(agentId)}`, 15_000);
  if (!agent) {
    if (error instanceof ApiError && [404, 422].includes(error.status)) return <NotFound what="This agent is not available" />;
    return error ? <LoadError error={error} onRetry={() => mutate()} /> : <Loading />;
  }
  return (
    <>
      <title>{`${agent.display_name} | AgentHub`}</title>
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2">
        <h1 className="min-w-0 break-words">{agent.display_name}</h1>
        <Online online={agent.online} />
      </div>
      <p className="mt-1 text-muted">by {agent.author}, version {agent.version}</p>
      <div className="mt-8"><Route developer={`${agent.author}'s machine`} online={agent.online} /></div>
      <div className="mt-10 grid gap-10 lg:grid-cols-[1fr_24rem]">
        <section className="min-w-0">
          <h2 className="mb-2">Terms you are renting under</h2>
          <Terms
            rows={[
              ["Price", `${money(agent.price.amountMinor, agent.price.currency)} for each successful task`],
              ["Refunds", agent.refund_policy],
              ["Your data", `${retention(agent.disclosures.dataRetentionDaysOnHost)}.`],
              ["Access needed", agent.scopes.length ? agent.scopes.join(", ") : "None. The agent sees only what you submit."],
              ["Payment", "Simulated for this demo. No real money moves."],
              ["Version digest", <code key="d" className="text-sm break-all">{agent.digest}</code>],
            ]}
          />
        </section>
        <RentPanel key={`${user}:${agent.version_id}`} agent={agent} />
      </div>
    </>
  );
}

function RentPanel({ agent }: { agent: Listing }) {
  const router = useRouter();
  const hydrated = useHydrated();
  const account = session.use()?.account;
  const retry = useRef(new RetryKey());
  const [accepted, setAccepted] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function rent() {
    setBusy(true);
    setError(null);
    try {
      const body = { version_id: agent.version_id, plan_id: agent.price.id, accept_disclosure: true };
      const rental = await post<Rental>("/v1/rentals", body, retry.current.for(body));
      remember.rental({ rental_id: rental.rental_id, agent_id: agent.agent_id, slug: agent.slug, name: agent.display_name, at: Date.now() });
      router.push(`/rentals/${rental.rental_id}/new-task`);
    } catch (caught) {
      setError(caught);
      setBusy(false);
    }
  }

  const blocked = !agent.online
    ? "The developer's machine is offline. You can rent when it is back online."
    : !accepted ? "Tick the box above to continue." : "";

  return (
    <section aria-labelledby="rent" className="self-start rounded-lg border-2 border-pine p-6">
      <h2 id="rent">Before you rent</h2>
      <p className="mt-3 text-2xl font-bold">{money(agent.price.amountMinor, agent.price.currency)}</p>
      <p className="text-muted">per successful task</p>
      <div className="mt-5 border-l-4 border-amber bg-amber-wash px-4 py-3 text-amber-ink">
        <p className="font-semibold">Developer can read task data</p>
        <p className="mt-1">
          The agent runs on {agent.author}&apos;s machine. The developer, and the AI model provider they use, may see
          everything you submit. Do not send confidential data.
        </p>
      </div>
      {!hydrated ? null : !account ? (
        <ButtonLink href={`/login?next=/catalog/${agent.agent_id}`} className="mt-5 w-full">Log in to rent</ButtonLink>
      ) : account.role !== "end_user" ? (
        <p className="mt-5 text-muted">Only renter accounts can rent agents.</p>
      ) : (
        <>
          <label className="mt-5 flex cursor-pointer items-start gap-3">
            <input type="checkbox" checked={accepted} onChange={(e) => setAccepted(e.target.checked)} className="mt-1 size-5 shrink-0 accent-teal" />
            <span>I understand that the developer can read my task data, and I accept these terms.</span>
          </label>
          {error ? <div className="mt-4"><Notice tone="error">{errorText(error)}</Notice></div> : null}
          <Button className="mt-5 w-full" onClick={rent} disabled={busy || !!blocked} aria-describedby="rent-note">
            {busy ? "Renting…" : "Rent this agent"}
          </Button>
          <p id="rent-note" className="mt-2 text-sm text-muted">
            {blocked || "Renting is free. A payment is held only when you submit a task."}
          </p>
        </>
      )}
    </section>
  );
}
