import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { platformSettings } from "@/lib/data";
import { fmtNum } from "@/lib/format";
import { DataRow, LinkButton, Note, Num } from "@/components/ui/primitives";
import { AuthShell } from "@/components/chrome/authShell";
import { IconClock } from "@/components/chrome/icons";

/* Expired session (NFR-SEC-05).
 *
 * This screen exists because the alternative is worse: a console that
 * silently 401s mid-task looks like a bug, and the user's next move is to
 * reload and lose their place. Saying which of the two timeouts fired, and
 * that nothing in progress was lost, turns a failure into an explanation.
 *
 * `?reason=absolute` distinguishes the eight-hour ceiling from the
 * thirty-minute idle timeout. They are different facts and a user who was
 * actively working for eight hours should not be told they were idle. */

/* Reads `?reason` to tell the idle timeout from the absolute one. */
export const instant = false;

export default async function SessionExpiredPage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  searchParams: Promise<{ reason?: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const { reason } = await searchParams;
  const t = makeT(locale);
  const { session } = platformSettings();
  const absolute = reason === "absolute";

  return (
    <AuthShell
      locale={locale}
      t={t}
      title={t("auth.expiredTitle")}
      subtitle={absolute ? t("auth.expiredAbsolute") : t("auth.expiredIdle")}
      below={<Note tone="good">{t("auth.expiredWorkSafe")}</Note>}
    >
      <div className="flex items-center gap-2.5 rounded-sm border border-border bg-sunken px-3 py-2.5">
        <IconClock className="size-[18px] shrink-0 text-ink-3" />
        <p className="min-w-0 text-ui text-ink-2">
          {absolute ? t("auth.expiredIdle") : t("auth.expiredAbsolute")}
        </p>
      </div>

      <div className="flex flex-col">
        <p className="label pb-1">{t("auth.expiredPolicy")}</p>
        <dl className="flex flex-col">
          <DataRow label={t("settings.absoluteLifetime")}>
            <Num>{fmtNum(session.absoluteHours, locale)}h</Num>
          </DataRow>
          <DataRow label={t("settings.idleTimeout")}>
            <Num>{fmtNum(session.idleMinutes, locale)} min</Num>
          </DataRow>
          <DataRow label={t("settings.invalidateOnRoleChange")}>
            {session.invalidateOnRoleChange ? t("common.yes") : t("common.no")}
          </DataRow>
        </dl>
      </div>

      <LinkButton
        href={`/${locale}/login`}
        variant="primary"
        size="lg"
        className="w-full justify-center"
      >
        {t("auth.signInAgain")}
      </LinkButton>
    </AuthShell>
  );
}
