import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { PortalShell } from "@/components/chrome/shell";
import { PORTAL_USER, tenantById } from "@/lib/mock/tenants";
import { portalTenantId } from "@/lib/data";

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
     tenant's data (FR-POR-07). */
  const tenant = tenantById(portalTenantId);

  return (
    <PortalShell
      locale={locale}
      t={t}
      tenantName={locale === "ar" ? tenant.nameAr : tenant.name}
      tenantMark={tenant.mark}
      tenantAccent={tenant.accent}
      userName={locale === "ar" ? PORTAL_USER.nameAr : PORTAL_USER.name}
      userRole={t(`roles.${PORTAL_USER.role}`)}
    >
      {children}
    </PortalShell>
  );
}
