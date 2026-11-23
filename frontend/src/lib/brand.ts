/* The operator's own identity.
 *
 * This is the only hard-coded display data left in the frontend, and it is
 * not a fixture standing in for something the API will provide: it is the
 * MSSP's own branding — the name on the product, not a record about a
 * client. Every tenant, user, case and finding comes from /api/v1/.
 *
 * Re-brand the demo by editing this file and nothing else.
 */

export const OPERATOR = {
  name: "Sentinel",
  nameAr: "سنتينل",
  legal: "Operator Managed Security Services",
  legalAr: "خدمات الأمن السيبراني المُدارة",
  /** Shown on the sign-in and password-reset screens so somebody locked out
   *  has an address to write to. The authoritative mailbox list is in the
   *  backend; this is the one a signed-out visitor can be told. */
  reportsMailbox: "reports@sentinel-mssp.example",
  supportMailbox: "ops@sentinel-mssp.example",
} as const;

/** Mailboxes are configured in the backend; these are display fallbacks. */
export const OPERATOR_MAILBOXES = {
  reports: "reports@sentinel-mssp.example",
  takedowns: "takedowns@sentinel-mssp.example",
  alerts: "alerts@sentinel-mssp.example",
} as const;
