import type { ReactNode } from "react";
import { inOrder, label } from "@/lib/format";

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

function Table({ rows }: { rows: Record<string, unknown>[] }) {
  const columns = inOrder([...new Set(rows.flatMap(Object.keys))]);
  const numeric = new Set(columns.filter((c) => rows.some((row) => typeof row[c] === "number")));
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-left">
        <thead>
          <tr className="border-b-2 border-line">
            {columns.map((c) => <th key={c} className={`py-2 pr-4 font-medium text-muted ${numeric.has(c) ? "text-right" : ""}`}>{label(c)}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i} className="border-b border-line">
              {columns.map((c) => <td key={c} className={`py-2 pr-4 align-top ${numeric.has(c) ? "text-right" : ""}`}><Value value={Object.hasOwn(row, c) ? row[c] : undefined} /></td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Value({ value }: { value: unknown }): ReactNode {
  if (value === null || value === undefined || value === "") return <span className="text-muted">Not found</span>;
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "number") return value.toLocaleString("en-US", { maximumFractionDigits: 10 });
  if (typeof value === "string") return <span className="break-words whitespace-pre-wrap">{value}</span>;
  if (Array.isArray(value)) {
    if (!value.length) return <span className="text-muted">None</span>;
    if (value.every(isRecord)) return <Table rows={value} />;
    return <ul className="list-disc pl-5">{value.map((item, i) => <li key={i}><Value value={item} /></li>)}</ul>;
  }
  return <Output value={value as Record<string, unknown>} />;
}

/** Hiện output của bất kỳ agent nào. Nội dung là văn bản của bên thứ ba, không render HTML. */
export function Output({ value }: { value: Record<string, unknown> }) {
  if (!Object.keys(value).length) return <span className="text-muted">None</span>;
  return (
    <dl className="divide-y divide-line">
      {inOrder(Object.keys(value)).map((key) => (
        <div key={key} className="grid gap-x-6 gap-y-1 py-3 sm:grid-cols-[10rem_1fr]">
          <dt className="text-muted">{label(key)}</dt>
          <dd className="min-w-0 font-medium"><Value value={value[key]} /></dd>
        </div>
      ))}
    </dl>
  );
}
