import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { CompetitionConsole } from "@/components/competition/competition-console";
import { AuthenticationRequiredError, requireWorkspace } from "@/lib/auth";

export const metadata: Metadata = {
  title: "Concorrência | Kiara",
  description:
    "Análise própria de audiências públicas de concorrentes, com arquivo seguro na Kiara.",
};

export const dynamic = "force-dynamic";

export default async function CompetitionPage() {
  let isSystemAdmin = false;
  try {
    ({ isSystemAdmin } = await requireWorkspace());
  } catch (error) {
    if (error instanceof AuthenticationRequiredError) redirect("/sign-in");
    throw error;
  }
  // Instagram competitor analysis is not part of the product sold to clients (leads, capture and CRM): administrators only.
  if (!isSystemAdmin) redirect("/app");
  return <CompetitionConsole />;
}
