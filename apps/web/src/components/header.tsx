"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { session } from "@/lib/session";
import { useHydrated } from "@/lib/storage";
import type { Role } from "@/lib/types";

const CATALOG = { href: "/catalog", text: "Catalog" };
const NAV: Record<Role, { href: string; text: string }[]> = {
  end_user: [CATALOG, { href: "/tasks", text: "My tasks" }],
  developer: [{ href: "/developer", text: "Console" }, CATALOG],
  admin: [{ href: "/admin/review", text: "Review queue" }, CATALOG],
};

function logOut() {
  session.set(null);
  // Tải lại cả trang để xoá dữ liệu của tài khoản cũ khỏi bộ nhớ đệm.
  location.assign("/login");
}

export function Header() {
  const path = usePathname();
  const hydrated = useHydrated();
  const account = session.use()?.account;
  const links = account ? NAV[account.role] : [CATALOG];
  return (
    <header className="bg-pine text-white">
      <div className="mx-auto flex min-h-16 max-w-6xl flex-wrap items-center gap-x-6 gap-y-1 px-4 py-2 sm:px-6">
        <Link href="/catalog" className="text-lg font-bold tracking-tight focus-visible:outline-amber">AgentHub</Link>
        <nav aria-label="Main" className="flex gap-1">
          {links.map(({ href, text }) => (
            <Link
              key={href}
              href={href}
              aria-current={path.startsWith(href) ? "page" : undefined}
              className="rounded px-3 py-2 text-mist decoration-amber decoration-2 underline-offset-8 hover:text-white focus-visible:outline-amber aria-[current]:text-white aria-[current]:underline"
            >
              {text}
            </Link>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-3 text-sm">
          {!hydrated ? null : account ? (
            <>
              <span className="max-w-40 truncate">{account.display_name}</span>
              <button onClick={logOut} className="rounded border border-white/50 px-3 py-1.5 hover:bg-white/10 focus-visible:outline-amber">Log out</button>
            </>
          ) : (
            <Link href="/login" className="rounded border border-white/50 px-3 py-1.5 hover:bg-white/10 focus-visible:outline-amber">Log in</Link>
          )}
        </div>
      </div>
    </header>
  );
}
