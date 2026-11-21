import type { Tenant } from "../types";

/* Fictional tenants. No real institution is named anywhere in this build —
 * every brand, domain and finding below is invented for demonstration.
 * Replace this file (and nothing else) to re-brand the demo.
 *
 * `accent` is the tenant's own mark colour, used only for the two-letter
 * TenantMark block. It is deliberately outside the design system's palette
 * and is never used for text, severity or state — tenant identity and
 * product semantics must not share a colour channel. */

export const OPERATOR = {
  name: "Sentinel",
  nameAr: "سنتينل",
  legal: "Operator Managed Security Services",
  legalAr: "خدمات الأمن السيبراني المُدارة",
  reportsMailbox: "reports@sentinel-mssp.example",
  takedownsMailbox: "takedowns@sentinel-mssp.example",
  alertsMailbox: "alerts@sentinel-mssp.example",
};

/** The signed-in operator user, used for four-eyes demonstration. */
export const CURRENT_USER = {
  name: "Layla Al-Harbi",
  nameAr: "ليلى الحربي",
  initials: "LA",
  role: "approver" as const,
  email: "l.alharbi@sentinel-mssp.example",
};

export const ANALYSTS = [
  { name: "Omar Siddiqui", nameAr: "عمر صدّيقي", initials: "OS" },
  { name: "Noura Al-Qahtani", nameAr: "نورة القحطاني", initials: "NQ" },
  { name: "Faisal Al-Dosari", nameAr: "فيصل الدوسري", initials: "FD" },
  { name: "Layla Al-Harbi", nameAr: "ليلى الحربي", initials: "LA" },
];

export const TENANTS: Tenant[] = [
  {
    id: "t-alnoor",
    name: "Bank Al-Noor",
    nameAr: "بنك النور",
    shortName: "Al-Noor",
    sector: "Retail and corporate banking",
    sectorAr: "الخدمات المصرفية للأفراد والشركات",
    tier: "enterprise",
    lifecycle: "active",
    mark: "AN",
    accent: "#1c5fa8",
    openCases: 34,
    criticalCases: 3,
    monitoredAssets: 96,
    removedTotal: 212,
    takedownsUsed: 38,
    takedownsAllowed: null,
    cadence: "hourly",
    brandSeedExpires: "2027-09-30T00:00:00Z",
    fourEyesRequired: true,
    holdMinutes: 30,
    timeoutPolicy: "hold_indefinitely",
  },
  {
    id: "t-tahweel",
    name: "Tahweel Pay",
    nameAr: "تحويل باي",
    shortName: "Tahweel",
    sector: "Payments and remittance",
    sectorAr: "المدفوعات والحوالات",
    tier: "pro",
    lifecycle: "active",
    mark: "TP",
    accent: "#1f6b33",
    openCases: 19,
    criticalCases: 1,
    monitoredAssets: 41,
    removedTotal: 87,
    takedownsUsed: 31,
    takedownsAllowed: 50,
    cadence: "every_6h",
    brandSeedExpires: "2027-03-14T00:00:00Z",
    fourEyesRequired: true,
    holdMinutes: 30,
    timeoutPolicy: "hold_indefinitely",
  },
  {
    id: "t-masar",
    name: "Al-Masar Insurance",
    nameAr: "تأمين المسار",
    shortName: "Al-Masar",
    sector: "General and health insurance",
    sectorAr: "التأمين العام والصحي",
    tier: "pro",
    lifecycle: "active",
    mark: "MI",
    accent: "#8a5a1f",
    openCases: 11,
    criticalCases: 0,
    monitoredAssets: 28,
    removedTotal: 44,
    takedownsUsed: 12,
    takedownsAllowed: 50,
    cadence: "every_6h",
    brandSeedExpires: "2026-12-31T00:00:00Z",
    fourEyesRequired: true,
    holdMinutes: 45,
    timeoutPolicy: "hold_indefinitely",
  },
  {
    id: "t-saafi",
    name: "Saafi Capital",
    nameAr: "صافي كابيتال",
    shortName: "Saafi",
    sector: "Asset management",
    sectorAr: "إدارة الأصول",
    tier: "basic",
    lifecycle: "onboarding",
    mark: "SC",
    accent: "#6b4f8a",
    openCases: 4,
    criticalCases: 0,
    monitoredAssets: 5,
    removedTotal: 2,
    takedownsUsed: 1,
    takedownsAllowed: 10,
    cadence: "daily",
    brandSeedExpires: null,
    fourEyesRequired: true,
    holdMinutes: 30,
    timeoutPolicy: "hold_indefinitely",
  },
];

export const DEFAULT_TENANT_ID = "t-alnoor";

export function tenantById(id: string): Tenant {
  return TENANTS.find((t) => t.id === id) ?? TENANTS[0];
}

/** The tenant whose users the client portal is signed in as. */
export const PORTAL_TENANT_ID = "t-alnoor";

export const PORTAL_USER = {
  name: "Hessa Al-Mutairi",
  nameAr: "حصة المطيري",
  initials: "HM",
  role: "client_admin" as const,
  email: "h.almutairi@alnoor.example",
};
