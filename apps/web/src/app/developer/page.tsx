"use client";

import { Listings } from "@/components/developer/listings";
import { Machines } from "@/components/developer/machines";
import { RequireRole } from "@/components/require-role";
import { LoadError, Loading } from "@/components/ui";
import { money } from "@/lib/format";
import type { Earnings as Total } from "@/lib/types";
import { useApi } from "@/lib/use-api";

export default function Page() {
  return (
    <RequireRole role="developer">
      <title>Developer console | AgentHub</title>
      <h1>Developer console</h1>
      <p className="mt-2 max-w-2xl text-muted">Your agents run on your own machine. Pair it, keep it online, and earn from each successful task.</p>
      <div className="mt-10 space-y-14">
        <Machines />
        <Listings />
        <Earnings />
      </div>
    </RequireRole>
  );
}

function Earnings() {
  const { data, error, mutate } = useApi<Total[]>("/v1/earnings", 15_000);
  return (
    <section aria-labelledby="earnings">
      <h2 id="earnings" className="mb-3">Earnings</h2>
      {data ? (
        data.length ? (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[34rem] text-right">
              <thead>
                <tr className="border-b-2 border-line text-muted">
                  <th className="py-2 text-left font-medium">Currency</th>
                  <th className="py-2 font-medium">Renters paid</th>
                  <th className="py-2 font-medium">Platform fee</th>
                  <th className="py-2 font-medium">Payment fee</th>
                  <th className="py-2 font-medium">You earned</th>
                </tr>
              </thead>
              <tbody>
                {data.map((e) => (
                  <tr key={e.currency} className="border-b border-line">
                    <td className="py-3 text-left">{e.currency}</td>
                    <td>{money(e.gross_minor, e.currency)}</td>
                    <td>{money(e.platform_fee_minor, e.currency)}</td>
                    <td>{money(e.provider_fee_minor, e.currency)}</td>
                    <td className="text-lg font-bold">{money(e.developer_share_minor, e.currency)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="mt-2 text-sm text-muted">Simulated amounts. No real money moves.</p>
          </div>
        ) : <p className="rounded-md bg-mist p-6">No earnings yet. You earn when a renter&apos;s task succeeds.</p>
      ) : error ? <LoadError error={error} onRetry={() => mutate()} /> : <Loading rows={1} />}
    </section>
  );
}
