"use client";

import { session } from "./session";
import { createStore } from "./storage";

/**
 * Hợp đồng v1 chưa có API liệt kê rental, run và agent của tôi, nên trình duyệt tự
 * nhớ mã theo từng tài khoản. Không lưu input, output hay token ở đây.
 */
export type RentalNote = { rental_id: string; agent_id: string; slug: string; name: string; at: number };
export type RunNote = { run_id: string; rental_id: string; name: string; at: number };
export type SubmissionNote = {
  agent_id: string;
  slug: string;
  name: string;
  version_id?: string;
  version?: string;
  at: number;
};
type History = { rentals: RentalNote[]; runs: RunNote[]; agents: SubmissionNote[] };

const EMPTY: History = { rentals: [], runs: [], agents: [] };
const LIMIT = 50;
const store = createStore<Record<string, History>>("agenthub.history.v1", {});

export function useHistory(): History {
  const all = store.use();
  const user = session.use()?.account.user_id;
  return (user && all[user]) || EMPTY;
}

function update(change: (history: History) => History): void {
  const user = session.get()?.account.user_id;
  if (!user) return;
  const all = store.get();
  store.set({ ...all, [user]: change(all[user] ?? EMPTY) });
}

const put = <T,>(items: T[], item: T, same: (other: T) => boolean): T[] =>
  [item, ...items.filter((other) => !same(other))].slice(0, LIMIT);

export const remember = {
  rental: (note: RentalNote) =>
    update((h) => ({ ...h, rentals: put(h.rentals, note, (r) => r.rental_id === note.rental_id) })),
  run: (note: RunNote) =>
    update((h) => ({ ...h, runs: put(h.runs, note, (r) => r.run_id === note.run_id) })),
  // Một dòng cho mỗi version; dòng chưa có version được thay khi nộp xong.
  agent: (note: SubmissionNote) =>
    update((h) => ({
      ...h,
      agents: put(
        h.agents,
        note,
        (a) => a.agent_id === note.agent_id && (!a.version_id || a.version_id === note.version_id),
      ),
    })),
};
