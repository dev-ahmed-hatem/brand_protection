/* The operator's own identity.
 *
 * This is the only hard-coded display data left in the frontend, and it is
 * not a fixture standing in for something the API will provide: it is the
 * MSSP's own branding — the name on the product, not a record about a
 * client. Every tenant, user, case and finding comes from /api/v1/.
 *
 * Two Arabic forms, deliberately. `nameAr` carries the kasra under the ح
 * (U+0650, sitting between the ح and the ص) and is the wordmark: it is what a
 * reader sees, and it is what a screen reader needs in order to say ḥiṣnak
 * rather than ḥasanak. `nameArPlain` is the same word without the mark, and it
 * is what anything a machine compares has to use — a diacritic is a real
 * codepoint, so `حِصنك !== حصنك` in every equality test, index lookup, slug and
 * filename in the system, and nobody types a kasra into a search box. Use
 * `nameAr` to show the name and `nameArPlain` to match it. There is no case
 * for one standing in for the other.
 *
 * The name on screen comes from here. The copy in `src/i18n/*.json` under
 * `app.name` feeds the document <title> and nothing else, and the backend
 * holds its own — `BRAND` in `backend/config/settings/base.py`, which is also
 * what `seed_demo` writes into the demo database. Three places, one name; a
 * rebrand has to visit all three.
 */

export const OPERATOR = {
  name: "Hisnak",
  /** Vocalized. The wordmark, headings, <title>, report covers — display only. */
  nameAr: "حِصنك",
  /** Unvocalized. Comparison, search, slugs, and any key or value position. */
  nameArPlain: "حصنك",
  legal: "Hisnak Managed Security Services",
  legalAr: "حِصنك لخدمات الأمن السيبراني المُدارة",
  /** Shown on the sign-in and password-reset screens so somebody locked out
   *  has an address to write to. The authoritative mailbox list is in the
   *  backend; this is the one a signed-out visitor can be told. */
  reportsMailbox: "reports@hisnak.example",
  supportMailbox: "ops@hisnak.example",
} as const;

/** Mailboxes are configured in the backend; these are display fallbacks. */
export const OPERATOR_MAILBOXES = {
  reports: "reports@hisnak.example",
  takedowns: "takedowns@hisnak.example",
  alerts: "alerts@hisnak.example",
} as const;
