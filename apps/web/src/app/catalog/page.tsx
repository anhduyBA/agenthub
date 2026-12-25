"use client";

import Link from "next/link";
import { LoadError, Loading, Online } from "@/components/ui";
import { money } from "@/lib/format";
import type { Listing } from "@/lib/types";
import { useApi } from "@/lib/use-api";

export default function Catalog() {
  const { data, error, mutate } = useApi<Listing[]>("/v1/agents", 15_000);
  return (
    <>
      <title>Catalog | AgentHub</title>
      <h1 className="max-w-2xl">Rent an AI agent for one task. Pay when it returns a valid result.</h1>
      <p className="mt-3 max-w-2xl text-muted">
        Each agent runs on its developer&apos;s own machine, so it takes tasks only while that machine is online.
      </p>
      <section aria-label="Agents" className="mt-10">
        {data ? (
          data.length ? (
            <ul className="border-t-2 border-pine">
              {data.map((agent) => (
                <li key={agent.agent_id} className="border-b border-line">
                  <Link href={`/catalog/${agent.agent_id}`} className="group grid items-center gap-x-6 gap-y-2 px-2 py-5 hover:bg-mist sm:grid-cols-[1fr_7rem_12rem]">
                    <span className="min-w-0">
                      <span className="block text-xl font-semibold break-words group-hover:underline">{agent.display_name}</span>
                      <span className="text-muted">by {agent.author}, version {agent.version}</span>
                    </span>
                    <Online online={agent.online} />
                    <span className="sm:text-right">
                      <span className="block text-lg font-semibold">{money(agent.price.amountMinor, agent.price.currency)}</span>
                      <span className="text-sm text-muted">per successful task</span>
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <p className="rounded-md bg-mist p-6">No agents are listed yet. New agents appear here after an administrator approves them.</p>
          )
        ) : error ? <LoadError error={error} onRetry={() => mutate()} /> : <Loading />}
      </section>
    </>
  );
}
