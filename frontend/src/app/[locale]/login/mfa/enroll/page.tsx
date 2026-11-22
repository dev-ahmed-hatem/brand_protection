import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { RECOVERY_CODES } from "@/lib/mock/people";
import {
  Button,
  Card,
  CardBody,
  FieldLabel,
  Input,
  LinkButton,
  Note,
} from "@/components/ui/primitives";
import { AuthShell, AuthStep } from "@/components/chrome/authShell";
import { IconDownload, IconKey } from "@/components/chrome/icons";

/* MFA enrolment (NFR-SEC-04, AC-M0-05).
 *
 * Enforcement is at first sign-in: an invited operator reaches this screen
 * and cannot reach the console from it except by finishing. That is why
 * there is no "skip for now" — a mandatory control with a skip link is a
 * recommendation.
 *
 * The QR code is drawn as inline SVG from a fixed pattern rather than
 * generated. A real one encodes an `otpauth://` URI containing the setup
 * key, and no library is pulled in for a demo that cannot be scanned into a
 * working account anyway. It carries `aria-hidden` and the setup key sits
 * beside it as text, which is the accessible path in the real product too —
 * a QR code is unusable to a screen-reader user either way.
 *
 * Recovery codes are shown once. The screen says so, because a user who
 * assumes they can come back for them later is a support ticket at best. */

/** A fixed 21×21 module pattern. Deterministic, so it renders identically
 *  on the server and the client, with the three finder squares a real code
 *  has — enough to read as a QR code without pretending to be scannable. */
const QR_PATTERN = [
  "111111101010101111111",
  "100000100110101000001",
  "101110101001101011101",
  "101110100101101011101",
  "101110101100101011101",
  "100000101011001000001",
  "111111101010101111111",
  "000000001100100000000",
  "110101110011011010110",
  "001100010110100101001",
  "111011001001110011011",
  "010010110110001100100",
  "101101011001011010011",
  "000000001011010010110",
  "111111101100110101001",
  "100000100110001011011",
  "101110101011010110100",
  "101110100100101001011",
  "101110101101011010110",
  "100000100011100101001",
  "111111101010011011010",
];

function SetupQr({ label }: { label: string }) {
  const n = QR_PATTERN.length;
  return (
    <div className="shrink-0 rounded-sm border border-border bg-surface p-2.5">
      <svg
        viewBox={`0 0 ${n} ${n}`}
        role="img"
        aria-label={label}
        className="block size-[132px]"
        /* The code itself must stay LTR-oriented: a mirrored QR code does
           not scan, and `direction: rtl` on an ancestor does not flip an
           SVG's coordinate system — but a future `scale-x-[-1]` utility
           applied for RTL would. Pinned so that cannot happen by accident. */
        style={{ direction: "ltr" }}
        shapeRendering="crispEdges"
      >
        <rect width={n} height={n} fill="#ffffff" />
        {QR_PATTERN.flatMap((row, y) =>
          row.split("").map((cell, x) =>
            cell === "1" ? (
              <rect key={`${x}-${y}`} x={x} y={y} width="1" height="1" fill="#0f172a" />
            ) : null,
          ),
        )}
      </svg>
    </div>
  );
}

export default async function MfaEnrollPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  return (
    <AuthShell
      locale={locale}
      t={t}
      width="wide"
      title={t("auth.enrollTitle")}
      subtitle={t("auth.enrollSubtitle")}
    >
      <AuthStep n={1} title={t("auth.enrollStepApp")} hint={t("auth.enrollStepAppHint")}>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start">
          <SetupQr label={t("auth.enrollStepApp")} />
          <div className="flex min-w-0 flex-1 flex-col gap-1.5">
            <FieldLabel>{t("auth.enrollSecret")}</FieldLabel>
            {/* Grouped in fours. A 32-character base32 secret typed by hand
                from an unbroken run is where transcription errors come from. */}
            <code className="ident block break-all rounded-xs border border-border bg-sunken px-2.5 py-2 text-ui leading-relaxed text-ink">
              JBSW Y3DP EHPK 3PXP K5QW K3DF MR2W
            </code>
            <Button size="sm" className="self-start">
              {t("common.copy")}
            </Button>
          </div>
        </div>
      </AuthStep>

      <AuthStep n={2} title={t("auth.enrollStepVerify")}>
        <label className="flex max-w-[260px] flex-col gap-1.5">
          <FieldLabel>{t("auth.mfaCode")}</FieldLabel>
          <Input placeholder="000 000" mono className="h-10 text-center text-subhead tracking-[0.3em]" />
        </label>
      </AuthStep>

      <AuthStep n={3} title={t("auth.enrollStepCodes")} hint={t("auth.enrollCodesHint")}>
        <Card tone="flush">
          <CardBody className="px-3 py-3">
            <ul className="grid grid-cols-2 gap-x-4 gap-y-1.5 sm:grid-cols-4">
              {RECOVERY_CODES.map((code) => (
                <li key={code} className="ident text-body text-ink-2">
                  {code}
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
        <div className="flex flex-wrap gap-2">
          <Button size="sm">
            <IconDownload className="size-4" />
            {t("auth.downloadCodes")}
          </Button>
          <Button size="sm" variant="quiet">
            {t("common.copy")}
          </Button>
        </div>
      </AuthStep>

      <div className="flex flex-col gap-3 border-t border-border-subtle pt-4">
        <Note tone="accent">
          <span className="font-medium">{t("auth.preferKey")}</span> — {t("auth.preferKeyHint")}
        </Note>
        <Button size="md" className="self-start">
          <IconKey className="size-4" />
          {t("auth.preferKey")}
        </Button>
      </div>

      <LinkButton
        href={`/${locale}/console`}
        variant="primary"
        size="lg"
        className="w-full justify-center"
      >
        {t("auth.finishEnrolment")}
      </LinkButton>
    </AuthShell>
  );
}
