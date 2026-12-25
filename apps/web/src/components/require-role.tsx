"use client";

import { useRouter } from "next/navigation";
import { type ReactNode, useEffect } from "react";
import { HOME, session } from "@/lib/session";
import { useHydrated } from "@/lib/storage";
import type { Role } from "@/lib/types";
import { ButtonLink, Loading } from "./ui";

/** Chỉ để điều hướng cho đúng; quyền thật do API kiểm ở từng lời gọi. */
export function RequireRole({ role, children }: { role: Role; children: ReactNode }) {
  const router = useRouter();
  const hydrated = useHydrated();
  const account = session.use()?.account;
  const missing = hydrated && !account;
  useEffect(() => {
    if (missing) router.replace(`/login?next=${encodeURIComponent(location.pathname + location.search)}`);
  }, [missing, router]);
  if (!hydrated || !account) return <Loading />;
  if (account.role !== role)
    return (
      <div className="py-12">
        <h1>You do not have access to this page</h1>
        <p className="mt-2 mb-6 text-muted">You are logged in as {account.display_name}.</p>
        <ButtonLink href={HOME[account.role]}>Go to your home page</ButtonLink>
      </div>
    );
  return children;
}
