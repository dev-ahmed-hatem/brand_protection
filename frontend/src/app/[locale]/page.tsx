import { notFound, redirect } from "next/navigation";
import { isLocale } from "@/i18n";

/** /en and /ar land on the operator console, which is the primary product. */
export default async function LocaleIndex({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  redirect(`/${locale}/console`);
}
