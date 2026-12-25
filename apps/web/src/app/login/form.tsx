"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { Button, Notice } from "@/components/ui";
import { ApiError, errorText, newKey, post } from "@/lib/api";
import { HOME, safeNext, session } from "@/lib/session";
import type { Session } from "@/lib/types";

export function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const account = session.use()?.account;
  const password = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const target = account && safeNext(params.get("next"), HOME[account.role]);

  // Chạy cả khi vừa đăng nhập xong lẫn khi mở trang này lúc đã có phiên.
  useEffect(() => {
    if (target) router.replace(target);
  }, [target, router]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      const body = { email: String(form.get("email")).trim(), password: form.get("password") };
      session.set(await post<Session>("/v1/auth/login", body, newKey()));
    } catch (caught) {
      const wrong = caught instanceof ApiError && caught.status === 401;
      setError(wrong ? "Email or password is incorrect." : errorText(caught));
      if (wrong && password.current) {
        password.current.value = "";
        password.current.focus();
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-sm py-8">
      <h1>Log in</h1>
      {/* method=post: nếu bấm gửi trước khi JavaScript chạy, mật khẩu không lọt vào URL. */}
      <form method="post" onSubmit={submit} className="mt-6 space-y-5">
        {params.has("expired") && !error ? <Notice tone="warn">Your session has expired. Log in to continue.</Notice> : null}
        {error ? <Notice tone="error">{error}</Notice> : null}
        <label className="block font-medium">
          Email
          <input className="field mt-1 font-normal" name="email" type="email" autoComplete="username" required maxLength={254} readOnly={busy} />
        </label>
        <label className="block font-medium">
          Password
          <input ref={password} className="field mt-1 font-normal" name="password" type="password" autoComplete="current-password" required readOnly={busy} />
        </label>
        <Button type="submit" className="w-full" disabled={busy}>{busy ? "Logging in…" : "Log in"}</Button>
      </form>
    </div>
  );
}
