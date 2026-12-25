"use client";

import { useRouter } from "next/navigation";
import { Fragment, type ReactNode, useEffect } from "react";
import { HOME, session } from "@/lib/session";
import { useHydrated } from "@/lib/storage";
import { useApi } from "@/lib/use-api";
import type { Account, Role } from "@/lib/types";
import { ButtonLink, LoadError, Loading } from "./ui";

/** Chỉ để điều hướng cho đúng; quyền thật do API kiểm ở từng lời gọi. */
export function RequireRole({ role, children }: { role: Role; children: ReactNode }) {
  const router = useRouter();
  const hydrated = useHydrated();
  const current = session.use();
  const { data: account, error, mutate } = useApi<Account>(current ? "/v1/auth/me" : null);
  const missing = hydrated && !current;
  useEffect(() => {
    if (missing) router.replace(`/login?next=${encodeURIComponent(location.pathname + location.search)}`);
  }, [missing, router]);
  if (!hydrated || !current) return <Loading />;
  if (!account && error) return <LoadError error={error} onRetry={() => mutate()} />;
  if (!account) return <Loading />;
  if (account.role !== role)
    return (
      <div className="py-12">
        <h1>You do not have access to this page</h1>
        <p className="mt-2 mb-6 text-muted">You are logged in as {account.display_name}.</p>
        <ButtonLink href={HOME[account.role]}>Go to your home page</ButtonLink>
      </div>
    );
  return <Fragment key={account.user_id}>{children}</Fragment>;
}
