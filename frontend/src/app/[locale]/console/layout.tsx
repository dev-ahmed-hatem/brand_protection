import { notFound, redirect } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { ConsoleShell } from "@/components/chrome/shell";
import { currentPrincipal } from "@/lib/data";

export default async function ConsoleLayout({
  children,
  params,
}: {
  children: React.ReactNode;
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();

  /* A tenant user has no console. Every screen here is cross-tenant by
     construction, so the server would refuse each of its reads and the page
     would render as a wall of errors — which looks like a broken product
     rather than a boundary being enforced. They go to their portal instead.

     This is navigation, not the control: the refusals happen server-side
     whether or not this redirect exists. */
  const principal = await currentPrincipal();
  if (principal.user.scope === "tenant") redirect(`/${locale}/portal`);

  return (
    <ConsoleShell locale={locale} t={makeT(locale)}>
      {children}
    </ConsoleShell>
  );
}
