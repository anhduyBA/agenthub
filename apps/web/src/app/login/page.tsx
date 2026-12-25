import type { Metadata } from "next";
import { Suspense } from "react";
import { LoginForm } from "./form";

export const metadata: Metadata = { title: "Log in | AgentHub" };

export default function Page() {
  return <Suspense><LoginForm /></Suspense>;
}
