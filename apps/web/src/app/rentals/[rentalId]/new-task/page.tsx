"use client";

import { useParams, useRouter } from "next/navigation";
import { type FormEvent, type ReactNode, useRef, useState } from "react";
import { RequireRole } from "@/components/require-role";
import { Button, ButtonLink, Confirm, LoadError, Loading, Notice, Online, Terms } from "@/components/ui";
import { ApiError, post, RetryKey } from "@/lib/api";
import { label, money, retention } from "@/lib/format";
import { remember, useHistory } from "@/lib/history";
import { buildInput, KNOWN_INPUTS, parseJsonInput } from "@/lib/input";
import { cancellation } from "@/lib/receipt";
import type { JsonSchema, Listing, Rental, Run } from "@/lib/types";
import { useApi } from "@/lib/use-api";

// Hoá đơn giả trong docs/demo-script.md.
const SAMPLE_INVOICE = `Harbour Print Ltd
INVOICE No: INV-2041
Date: 2026-12-02
Business cards x 500   HK$450.00
A2 posters x 20   HK$800.00
TOTAL HK$1,250.00`;

export default function Page() {
  return <RequireRole role="end_user"><NewTask /></RequireRole>;
}

function NewTask() {
  const { rentalId } = useParams<{ rentalId: string }>();
  const { data: rental, error, mutate } = useApi<Rental>(`/v1/rentals/${encodeURIComponent(rentalId)}`);
  const { data: catalog, error: catalogError } = useApi<Listing[]>("/v1/agents", 15_000);
  const note = useHistory().rentals.find((r) => r.rental_id === rentalId);
  if (!rental) return error ? <LoadError error={error} onRetry={() => mutate()} /> : <Loading />;
  // Chờ catalog để biết agent nào, rồi mới chọn form; không đổi form khi đang gõ.
  if (!note && !catalog && !catalogError) return <Loading />;

  const listing = catalog?.find((a) => a.version_id === rental.version_id);
  const name = note?.name ?? listing?.display_name ?? "your rented agent";
  const slug = note?.slug ?? listing?.slug ?? "";
  const price = money(rental.price.amountMinor, rental.price.currency);
  return (
    <>
      <title>New task | AgentHub</title>
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2">
        <h1 className="min-w-0 break-words">New task for {name}</h1>
        {/* Bản đã thuê có thể không còn là bản mới nhất, lúc đó catalog không cho biết online. */}
        {listing ? <Online online={listing.online} /> : null}
      </div>
      <div className="mt-8 grid gap-10 lg:grid-cols-[1fr_22rem]">
        {rental.status === "active" ? (
          <TaskForm key={rental.rental_id} rental={rental} name={name} slug={slug} price={price} offline={listing?.online === false} />
        ) : (
          <Notice tone="warn">
            <p className="mb-3">This rental is {rental.status}, so it cannot take new tasks.</p>
            <ButtonLink href="/catalog">Back to catalog</ButtonLink>
          </Notice>
        )}
        <aside>
          <h2 className="mb-2">Your rental terms</h2>
          <Terms
            rows={[
              ["Price", `${price} for each successful task`],
              ["Cancelling", cancellation(rental)],
              ["Platform fee", `${rental.fee_bps / 100}%, taken from the developer's share`],
              ["Your data", `The developer can read it. ${retention(rental.disclosures.dataRetentionDaysOnHost)}.`],
              ["Payment", rental.payment_status === "simulated" ? "Simulated. No real money moves." : label(rental.payment_status)],
            ]}
          />
        </aside>
      </div>
    </>
  );
}

function TaskForm({ rental, name, slug, price, offline }: { rental: Rental; name: string; slug: string; price: string; offline: boolean }) {
  const router = useRouter();
  // Catalog có thể đổi trong lúc nhập; giữ form và khoá gửi lại của rental hiện tại.
  const [schema] = useState(() => Object.hasOwn(KNOWN_INPUTS, slug) ? KNOWN_INPUTS[slug] : undefined);
  const retry = useRef(new RetryKey());
  const [asJson, setAsJson] = useState(!schema);
  const [values, setValues] = useState<Record<string, string>>({});
  const [json, setJson] = useState("{\n  \n}");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [ready, setReady] = useState<Record<string, unknown> | null>(null);

  function check(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (asJson || !schema) {
      const input = parseJsonInput(json);
      setErrors(input ? {} : { json: "Enter a valid JSON object, for example {\"text\": \"…\"}." });
      if (!input) document.getElementById("input-json")?.focus();
      setReady(input);
      return;
    }
    const result = buildInput(schema, values);
    setErrors(result.errors);
    const first = Object.keys(result.errors)[0];
    if (first) document.getElementById(`input-${first}`)?.focus();
    else setReady(result.input);
  }

  async function send() {
    const body = { rental_id: rental.rental_id, input: ready };
    try {
      const run = await post<Run>("/v1/runs", body, retry.current.for(body));
      retry.current.clear();
      remember.run({ run_id: run.run_id, rental_id: rental.rental_id, name, at: Date.now() });
      // 202 cả khi không có máy nhận: trang task đọc `state` và báo cho người thuê.
      router.push(`/tasks/${run.run_id}`);
    } catch (error) {
      if (error instanceof ApiError && error.code === "idempotency_conflict") retry.current.clear();
      throw error;
    }
  }

  return (
    <form onSubmit={check} noValidate className="min-w-0 space-y-6">
      {offline ? (
        <Notice tone="warn">The developer&apos;s machine is offline. If it is still offline when you submit, the task will not run and you will not be charged.</Notice>
      ) : null}
      {asJson || !schema ? (
        <FieldBox id="input-json" name="Task input (JSON)" hint="Use the input format that this agent's developer published." error={errors.json}>
          <textarea id="input-json" aria-required className="field" rows={12} spellCheck={false} value={json} onChange={(e) => setJson(e.target.value)} aria-invalid={!!errors.json} aria-describedby="input-json-note" />
        </FieldBox>
      ) : (
        Object.entries(schema.properties ?? {}).map(([key, field]) => (
          <SchemaField
            key={key}
            name={key}
            title={slug === "invoice-reader" && key === "text" ? "Invoice text" : label(key)}
            field={field}
            required={schema.required?.includes(key) ?? false}
            value={values[key] ?? ""}
            error={errors[key]}
            onChange={(value) => setValues((old) => ({ ...old, [key]: value }))}
          />
        ))
      )}
      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit">Submit task</Button>
        {slug === "invoice-reader" && !asJson ? (
          <Button look="secondary" onClick={() => (setValues({ text: SAMPLE_INVOICE }), setErrors({}))}>Use sample invoice</Button>
        ) : null}
        {schema ? (
          <button type="button" className="px-2 py-2 text-teal underline underline-offset-4" onClick={() => (setAsJson(!asJson), setErrors({}))}>
            {asJson ? "Use the form" : "Enter JSON instead"}
          </button>
        ) : null}
      </div>
      {ready ? (
        <Confirm title="Submit this task?" action="Submit task" onConfirm={send} onClose={() => setReady(null)}>
          <p><strong>{price}</strong> is held now. You pay that amount for a valid result. {cancellation(rental)}</p>
          <p>The developer can read what you submit.</p>
        </Confirm>
      ) : null}
    </form>
  );
}

function FieldBox({ id, name, hint, error, children }: { id: string; name: string; hint?: string; error?: string; children: ReactNode }) {
  return (
    <div>
      <label htmlFor={id} className="mb-1 block font-medium">{name}</label>
      {children}
      <p id={`${id}-note`} className={`mt-1 text-sm ${error ? "font-medium text-red" : "text-muted"}`}>{error ?? hint}</p>
    </div>
  );
}

function SchemaField({ name, title, field, required, value, error, onChange }: {
  name: string;
  title: string;
  field: JsonSchema;
  required: boolean;
  value: string;
  error?: string;
  onChange: (value: string) => void;
}) {
  const id = `input-${name}`;
  const list = field.type === "array";
  const long = list || (field.maxLength ?? 0) > 200;
  const props = {
    id, className: "field", value, "aria-invalid": !!error, "aria-required": required, "aria-describedby": `${id}-note`,
    onChange: (e: { target: { value: string } }) => onChange(e.target.value),
  };
  const limit = list ? "One item per line." : field.maxLength ? `Up to ${field.maxLength.toLocaleString("en-US")} characters.` : "";
  return (
    <FieldBox id={id} name={`${title}${required ? " *" : " (optional)"}`} hint={limit} error={error}>
      {long ? <textarea rows={list ? 4 : 10} {...props} /> : <input {...props} />}
    </FieldBox>
  );
}
