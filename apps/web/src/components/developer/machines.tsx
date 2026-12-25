"use client";

import { useEffect, useRef, useState } from "react";
import { Button, Confirm, Copy, Dialog, LoadError, Loading, Notice, Online } from "@/components/ui";
import { errorText, newKey, post, RetryKey } from "@/lib/api";
import { clock } from "@/lib/format";
import type { Host, PairingCode } from "@/lib/types";
import { useApi } from "@/lib/use-api";

export function Machines() {
  const [pairing, setPairing] = useState(false);
  const revokeKey = useRef(new RetryKey());
  const [revoking, setRevoking] = useState<Host | null>(null);
  const [message, setMessage] = useState("");
  // Đang chờ ghép máy thì hỏi dày hơn để cửa sổ tự đóng ngay khi máy vào.
  const { data: hosts, error, mutate } = useApi<Host[]>("/v1/hosts", pairing ? 3_000 : 15_000);

  async function revoke(host: Host) {
    await post(`/v1/hosts/${host.host_id}/revoke`, {}, revokeKey.current.for(host.host_id));
    setRevoking(null);
    setMessage(`${host.name} is disconnected.`);
    await mutate();
  }

  return (
    <section aria-labelledby="machines">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <h2 id="machines">Machines</h2>
        <Button onClick={() => (setMessage(""), setPairing(true))} disabled={!hosts}>Pair a machine</Button>
      </div>
      <div role="status">{message ? <div className="mb-3"><Notice>{message}</Notice></div> : null}</div>
      {hosts ? (
        hosts.length ? (
          <ul className="border-t border-line">
            {hosts.map((host) => (
              <li key={host.host_id} className="grid items-center gap-3 border-b border-line py-3 sm:grid-cols-[1fr_7rem_auto]">
                <span className="min-w-0 font-semibold break-words">{host.name}</span>
                <Online online={host.online} />
                <Button look="secondary" onClick={() => (setMessage(""), setRevoking(host))} aria-label={`Disconnect ${host.name}`}>Disconnect</Button>
              </li>
            ))}
          </ul>
        ) : <p className="rounded-md bg-mist p-6">No machines yet. Pair one to start receiving tasks.</p>
      ) : error ? <LoadError error={error} onRetry={() => mutate()} /> : <Loading rows={1} />}

      {pairing && hosts ? (
        <PairDialog
          hosts={hosts}
          onPaired={(host) => (setPairing(false), setMessage(`${host.name} is paired. Run agenthub host serve on it to go online.`))}
          onClose={() => setPairing(false)}
        />
      ) : null}
      {revoking ? (
        <Confirm title={`Disconnect ${revoking.name}?`} action="Disconnect" look="danger" onConfirm={() => revoke(revoking)} onClose={() => setRevoking(null)}>
          <p>The machine goes offline at once and its running task stops without a charge. To use it again you have to pair it with a new code.</p>
        </Confirm>
      ) : null}
    </section>
  );
}

function PairDialog({ hosts, onPaired, onClose }: { hosts: Host[]; onPaired: (host: Host) => void; onClose: () => void }) {
  const [known] = useState(() => new Set(hosts.map((h) => h.host_id)));
  const [code, setCode] = useState<PairingCode | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [now, setNow] = useState(Date.now);
  const added = code ? hosts.find((h) => !known.has(h.host_id)) : undefined;
  const done = useRef(false);

  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  useEffect(() => {
    if (!added || done.current) return;
    done.current = true;
    onPaired(added);
  }, [added, onPaired]);

  async function create() {
    setBusy(true);
    setError(null);
    try {
      setCode(await post<PairingCode>("/v1/hosts/pairing-codes", {}, newKey()));
      setNow(Date.now());
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  const left = code ? Date.parse(code.expires_at) - now : 0;
  const expired = !!code && left <= 0;
  const command = code ? `agenthub host login --server ${location.origin} --code ${code.pairing_code}` : "";
  return (
    <Dialog title="Pair a machine" onClose={onClose} busy={busy}>
      <div className="space-y-4">
        {code ? (
          <>
            <div className={expired ? "opacity-50" : ""}>
              <p className="text-muted">One-time code</p>
              <p className="flex flex-wrap items-center gap-2 text-3xl font-bold tracking-wide">{code.pairing_code} {expired ? null : <Copy text={code.pairing_code} what="pairing code" />}</p>
            </div>
            {expired ? <Notice tone="warn">This code has expired. Create a new one.</Notice> : (
              <>
                <p>Expires in {clock(left)}. Run this on the machine that has your agent:</p>
                <div className="flex items-start gap-2 rounded-md bg-mist p-3"><code className="min-w-0 flex-1 text-sm break-all">{command}</code><Copy text={command} what="command" /></div>
                <p className="text-muted">This window closes when the machine is paired.</p>
              </>
            )}
          </>
        ) : <p>Create a one-time code, then enter it on the machine that runs your agent. No inbound port is needed.</p>}
        {error ? <Notice tone="error">{errorText(error)}</Notice> : null}
        <div className="flex flex-wrap justify-end gap-3">
          <Button look="secondary" onClick={onClose} disabled={busy}>Close</Button>
          {!code || expired ? <Button onClick={create} disabled={busy}>{busy ? "Creating…" : code ? "Create a new code" : "Create code"}</Button> : null}
        </div>
      </div>
    </Dialog>
  );
}
