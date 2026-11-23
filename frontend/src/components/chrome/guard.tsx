import type { T } from "@/i18n";
import { can } from "@/lib/data";
import { Card, CardBody, SectionHead } from "@/components/ui/primitives";

/* Screen-level capability guards.
 *
 * FR-RBAC-02 is explicit that every decision is made server-side against the
 * authenticated principal, and that hiding a control is never the control.
 * This is not the control: the endpoints behind these screens each call
 * `require()` and refuse regardless of what is rendered here.
 *
 * What it is for: a role that cannot use a screen should be told so, in a
 * sentence, naming the capability. The alternative is what the product did
 * before — the page renders, every read on it fails, and the user sees either
 * a wall of errors or an empty screen that looks broken. Neither tells them
 * that the answer is "ask an administrator".
 */

/** Renders `children` only if the principal holds `capability`. */
export async function Guarded({
  capability,
  locale,
  t,
  children,
}: {
  capability: string;
  locale: string;
  t: T;
  children: React.ReactNode;
}) {
  if (await can(capability)) return <>{children}</>;
  return <NotPermitted capability={capability} locale={locale} t={t} />;
}

/** The refusal itself, which names what is missing. */
export function NotPermitted({
  capability,
  t,
}: {
  capability: string;
  locale: string;
  t: T;
}) {
  return (
    <div className="flex flex-col gap-5">
      <SectionHead title={t("common.notPermitted")} caption={t("common.notPermittedHint")} />
      <Card>
        <CardBody className="flex flex-col gap-2 px-5 py-6">
          <p className="text-ui text-ink-2">{t("common.notPermittedBody")}</p>
          {/* The capability name, verbatim. It is the term an administrator
              will search for, and it is the same string the server refused
              on — so a support conversation starts from the same word. */}
          <p className="ident text-meta text-ink-3" dir="ltr">
            {capability}
          </p>
        </CardBody>
      </Card>
    </div>
  );
}
