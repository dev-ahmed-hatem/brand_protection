import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { PortalShell } from "@/components/chrome/shell";
import { currentPrincipal } from "@/lib/data";

export default async function PortalLayout({
  children,
  params,
}: {
  children: React.ReactNode;
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  /* The portal's tenant comes from the session, never from the URL — there
     is no route parameter a tenant user could change to reach another
     tenant's data, because the endpoints do not read one (FR-POR-02). */
  const principal = await currentPrincipal();
  const tenant = principal.tenant;
  if (!tenant) notFound();
  const user = principal.user;

  return (
    <PortalShell
      locale={locale}
      t={t}
      tenantName={locale === "ar" ? tenant.nameAr : tenant.name}
      tenantMark={tenant.mark}
      tenantAccent={tenant.accent}
      userName={locale === "ar" && user.nameAr ? user.nameAr : user.name}
      userRole={t(`roles.${user.role}`)}
    >
      {children}
    </PortalShell>
  );
}
