"use client";

import useSWR from "swr";
import { ApiError, get } from "./api";
import { session } from "./session";

/** Đọc dữ liệu có cache. Khoá gồm tài khoản để không lẫn dữ liệu khi đổi người dùng. */
export function useApi<T>(path: string | null, refreshInterval: number | ((data?: T) => number) = 0) {
  const user = session.use()?.account.user_id ?? "public";
  return useSWR<T>(path && [path, user], ([url]: [string]) => get<T>(url), {
    refreshInterval,
    shouldRetryOnError: (error) => !(error instanceof ApiError && error.status < 500),
  });
}
