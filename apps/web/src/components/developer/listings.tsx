"use client";

import { type ChangeEvent, type FormEvent, useRef, useState } from "react";
import { Button, Confirm, Notice, Online } from "@/components/ui";
import { ApiError, get, post, RetryKey } from "@/lib/api";
import { dateTime, money } from "@/lib/format";
import { remember, type SubmissionNote, useHistory } from "@/lib/history";
import { session } from "@/lib/session";
import { parseManifest, statusOf } from "@/lib/manifest";
import type { Agent, Listing, Manifest, Version } from "@/lib/types";
import { useApi } from "@/lib/use-api";

export function Listings() {
  const { agents } = useHistory();
  const { data: catalog } = useApi<Listing[]>("/v1/agents", 15_000);
  return (
    <section aria-labelledby="listings">
      <h2 id="listings" className="mb-1">Agent listings</h2>
      <p className="mb-3 text-muted">Shows versions you submitted in this browser. An administrator reviews each version before it appears in the catalog.</p>
      {agents.length ? (
        <ul className="mb-8 border-t border-line">
          {agents.map((note) => <Row key={`${note.agent_id}${note.version_id}`} note={note} catalog={catalog} />)}
        </ul>
      ) : null}
      <Submit agents={agents} catalog={catalog} />
    </section>
  );
}

function Row({ note, catalog }: { note: SubmissionNote; catalog?: Listing[] }) {
  const { data: history, error } = useApi<Version[]>(note.version_id ? `/v1/agents/${note.agent_id}/versions` : null, 15_000);
  const listing = catalog?.find((a) => a.version_id === note.version_id);
  return (
    <li className="grid items-center gap-3 border-b border-line py-3 sm:grid-cols-[1fr_8rem_7rem]">
      <span className="min-w-0">
        <strong className="font-semibold break-words">{note.name}</strong> {note.version}
        <span className="block text-sm text-muted">{note.slug}, {dateTime(note.at)}</span>
      </span>
      <span className="font-medium">{note.version_id && !history && !error ? "Loading…" : statusOf(note, history)}</span>
      {listing ? <Online online={listing.online} /> : <span />}
    </li>
  );
}

function Submit({ agents, catalog }: { agents: SubmissionNote[]; catalog?: Listing[] }) {
  const [text, setText] = useState("");
  const [problem, setProblem] = useState("");
  const [ready, setReady] = useState<Manifest | null>(null);
  const [sent, setSent] = useState("");
  const agentKey = useRef(new RetryKey());
  const versionKey = useRef(new RetryKey());

  async function load(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (file) setText(await file.text());
    event.target.value = ""; // Cho phép chọn lại cùng một file sau khi sửa.
  }

  async function check(event: FormEvent) {
    event.preventDefault();
    setSent("");
    const result = await parseManifest(text);
    setProblem(typeof result === "string" ? result : "");
    setReady(typeof result === "string" ? null : result);
  }

  /** agent_id của slug này; đăng ký slug nếu chưa có. */
  async function agentId(slug: string): Promise<string> {
    const known = agents.find((a) => a.slug === slug)?.agent_id;
    if (known) return known;
    const body = { slug };
    try {
      return (await post<Agent>("/v1/agents", body, agentKey.current.for(body))).agent_id;
    } catch (error) {
      if (!(error instanceof ApiError) || error.code !== "conflict") throw error;
      // Slug đã có: có thể do chính tài khoản này đăng ký ở trình duyệt khác.
      const listed = (catalog ?? (await get<Listing[]>("/v1/agents"))).find((a) => a.slug === slug);
      if (listed) return listed.agent_id;
      throw new ApiError(409, "", `The name ${slug} is already registered. If you registered it, submit from the browser you used then. Otherwise choose another slug.`);
    }
  }

  async function submit(manifest: Manifest) {
    const user = session.get()?.account.user_id;
    const { slug, version, displayName } = manifest.metadata;
    const id = await agentId(slug);
    const note = { agent_id: id, slug, name: displayName, at: Date.now() };
    let created: Version;
    try {
      created = await post<Version>(`/v1/agents/${id}/versions`, manifest, versionKey.current.for(manifest));
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) throw new ApiError(404, "", `The name ${slug} belongs to another developer. Choose another slug.`);
      // Slug đã là của mình nên nhớ lại, để lần sửa sau không đăng ký lại.
      if (session.get()?.account.user_id === user && !agents.some((a) => a.agent_id === id)) remember.agent(note);
      if (error instanceof ApiError && error.code === "conflict") throw new ApiError(409, "", `Version ${version} already exists. Submitted versions cannot change, so raise metadata.version.`);
      throw error;
    }
    versionKey.current.clear();
    remember.agent({ ...note, version_id: created.version_id, version: created.version });
    setReady(null);
    setText("");
    setSent(`${displayName} ${version} is submitted for review.`);
  }

  const plan = ready?.spec?.pricingPlans?.[0];
  return (
    <form onSubmit={check} className="rounded-lg border border-line p-5">
      <h3>Submit a version</h3>
      <div role="status">{sent ? <div className="mt-3"><Notice>{sent}</Notice></div> : null}</div>
      <label htmlFor="manifest" className="mt-3 mb-1 block font-medium">Manifest (YAML or JSON)</label>
      <textarea id="manifest" className="field font-mono text-sm" rows={10} spellCheck={false} value={text} onChange={(e) => setText(e.target.value)} aria-invalid={!!problem} aria-describedby="manifest-note" />
      <p id="manifest-note" className={`mt-1 text-sm ${problem ? "font-medium text-red" : "text-muted"}`}>
        {problem || "Paste your agenthub.yaml, or open the file. Never put keys in a manifest."}
      </p>
      <div className="mt-4 flex flex-wrap items-center gap-4">
        <Button type="submit" disabled={!text.trim()}>Submit for review</Button>
        <label className="min-w-0 max-w-full text-sm">
          <span className="mr-2 font-medium">Open a file</span>
          <input type="file" accept=".yaml,.yml,.json" onChange={load} className="max-w-full text-muted file:mr-2 file:cursor-pointer file:rounded-md file:border file:border-solid file:border-teal file:bg-white file:px-3 file:py-2 file:font-semibold file:text-pine" />
        </label>
      </div>
      {ready ? (
        <Confirm title={`Submit ${ready.metadata.displayName} ${ready.metadata.version}?`} action="Submit for review" onConfirm={() => submit(ready)} onClose={() => setReady(null)}>
          {typeof plan?.amountMinor === "number" ? <p>Renters pay <strong>{money(plan.amountMinor, plan.currency)}</strong> for each successful task.</p> : null}
          <p>A submitted version cannot be edited. To change anything, submit a new version.</p>
        </Confirm>
      ) : null}
    </form>
  );
}
