"use client";

import { createStore } from "./storage";
import type { Role, Session } from "./types";

export const session = createStore<Session | null>("agenthub.session.v1", null);

export const HOME: Record<Role, string> = {
  end_user: "/catalog",
  developer: "/developer",
  admin: "/admin/review",
};

/** Chỉ nhận đường dẫn nội bộ, để ?next= không đưa người dùng sang trang khác. */
export function safeNext(next: string | null, fallback: string): string {
  if (!next?.startsWith("/")) return fallback;
  try {
    const url = new URL(next, "http://internal.invalid");
    return url.origin === "http://internal.invalid" ? url.pathname + url.search : fallback;
  } catch {
    return fallback;
  }
}

export function expireSession(): void {
  session.set(null);
  const here = location.pathname + location.search;
  location.assign(`/login?expired=1&next=${encodeURIComponent(here)}`);
}
