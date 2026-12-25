"use client";

import { useSyncExternalStore } from "react";

/** Kho localStorage dùng chung cho mọi component và mọi tab. */
export function createStore<T>(key: string, fallback: T) {
  let raw: string | null = null;
  let value = fallback;
  const listeners = new Set<() => void>();
  const notify = () => listeners.forEach((listener) => listener());

  function get(): T {
    if (typeof window === "undefined") return fallback;
    let next: string | null = null;
    try {
      next = localStorage.getItem(key);
    } catch {
      return value; // Trình duyệt chặn lưu trữ: giữ bản trong bộ nhớ.
    }
    if (next !== raw) {
      raw = next;
      try {
        value = next === null ? fallback : (JSON.parse(next) as T);
      } catch {
        value = fallback;
      }
    }
    return value;
  }

  function set(next: T): void {
    value = next;
    try {
      raw = JSON.stringify(next);
      localStorage.setItem(key, raw);
    } catch {
      raw = null;
    }
    notify();
  }

  function subscribe(listener: () => void): () => void {
    listeners.add(listener);
    window.addEventListener("storage", listener);
    return () => {
      listeners.delete(listener);
      window.removeEventListener("storage", listener);
    };
  }

  return {
    get,
    set,
    use: (): T => useSyncExternalStore(subscribe, get, () => fallback),
  };
}

const noop = () => () => {};
/** false trong lúc server render và hydrate, để không nháy sai trạng thái đăng nhập. */
export const useHydrated = (): boolean =>
  useSyncExternalStore(noop, () => true, () => false);
