import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { ConsoleShell } from "@/components/chrome/shell";

export default async function ConsoleLayout({
  children,
  params,
}: {
  children: React.ReactNode;
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();

  return (
    <ConsoleShell locale={locale} t={makeT(locale)}>
      {children}
    </ConsoleShell>
  );
}
