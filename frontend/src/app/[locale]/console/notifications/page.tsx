import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { listNotifications, listTenants, unreadNotificationCount } from "@/lib/data";
import { errorMessage } from "@/lib/formResult";
import { makeHref, toggleInList, type RawParams } from "@/lib/tableState";
import { MarkReadButton } from "@/components/domain/notificationForms";
import { fmtDateTime, fmtNum, lri, relative } from "@/lib/format";
import {
  Card,
  CardBody,
  CardHead,
  cn,
  DateText,
  EmptyState,
  FilterChip,
  Note,
  SectionHead,
  SeverityChip,
  Tag,
  TenantMark,
} from "@/components/ui/primitives";
import { IconAlert, IconBell, IconClock, IconMail, IconReports } from "@/components/chrome/icons";

/* In-app notifications (FR-COM-10).
 *
 * The requirement is that in-app notifications mirror email, and the screen
 * is built to let that be checked rather than asserted: every row carries
 * the time its email went out, and a row that went nowhere by email says
 * "in app only" instead of leaving a blank. Two channels that have silently
 * diverged is the failure this makes visible.
 *
 * Read state and the kind filter live in the URL, like every other list
 * here, so "my unread escalations" is a link.
 *
 * **"Mark all read" means what the viewer is looking at.** The endpoint takes
 * an optional list of ids, and which of its two forms a press sends is the
 * only interesting decision on this screen. Unfiltered, it sends none and
 * marks every unread notification — including the ones past the fifty rows
 * fetched, which a list of ids could never reach. Filtered by kind, it sends
 * the ids on screen, because a button pressed from a view of six escalations
 * must not also mark read twenty approvals nobody has looked at. The label
 * says which it is about to do, and the count in it is the number it will
 * actually move.
 *
 * That asymmetry matters because there is no way back: `read_at` is a
 * timestamp rather than a flag, so there is no "mark unread" and could not
 * be one without making "when did this person first see this" unanswerable.
 *
 * The unread filter alone is not a subset for this purpose — it hides read
 * rows, and those are already read. */

const KIND_ICON = {
  escalation: IconAlert,
  approval: IconClock,
  reply: IconMail,
  report: IconReports,
  system: IconBell,
  quota: IconBell,
} as const;

const KIND_TONE = {
  escalation: "bad",
  approval: "accent",
  reply: "warn",
  report: "neutral",
  system: "neutral",
  quota: "neutral",
} as const;

const KINDS = ["escalation", "approval", "reply", "report", "system", "quota"] as const;

export const instant = false;

export default async function NotificationsPage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  searchParams: Promise<RawParams>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const sp = await searchParams;
  const t = makeT(locale);
  const base = `/${locale}/console/notifications`;
  const href = (patch: Record<string, string | number | null | undefined>) =>
    makeHref(base, sp, patch);

  const kindFilter = (Array.isArray(sp.kind) ? sp.kind[0] : sp.kind)?.split(",").filter(Boolean) ?? [];
  const unreadOnly = sp.unread !== undefined;

  const error = errorMessage(
    locale,
    {
      error: typeof sp.error === "string" ? sp.error : undefined,
      m: typeof sp.m === "string" ? sp.m : undefined,
      mAr: typeof sp.mAr === "string" ? sp.mAr : undefined,
    },
    t("actions.failed"),
  );

  /* Where a press returns to: this view, with a refusal stripped but the
     filters kept — marking six escalations read lands back on the same six
     escalations rather than on an unfiltered list. */
  const view = href({ error: null, m: null, mAr: null });

  const tenants = await listTenants();
  const unread = await unreadNotificationCount();
  const all = await listNotifications({ unreadOnly });
  const rows = kindFilter.length ? all.filter((n) => kindFilter.includes(n.kind)) : all;

  /* What the header button will actually move. With a kind filter on, that is
     the unread rows rendered below it and nothing else; without one, it is
     every unread notification this user has, which is a number the page can
     report but not enumerate — the list stops at fifty. */
  const shownUnread = rows.filter((n) => !n.read).map((n) => n.id);
  const scoped = kindFilter.length > 0;
  const markCount = scoped ? shownUnread.length : unread;

  return (
    <div className="flex flex-col gap-5">
      <SectionHead
        title={t("notifications.title")}
        caption={t("notifications.subtitle")}
        trailing={
          <div className="flex flex-wrap items-center gap-2">
            <Link
              href={`/${locale}/console/profile`}
              className="t-fast text-body font-medium text-accent-text hover:underline"
            >
              {t("notifications.preferencesLink")}
            </Link>
            {/* The label names the scope, because the two scopes differ by
                more than a filter and the difference cannot be undone. */}
            <MarkReadButton
              ids={scoped ? shownUnread : null}
              label={
                scoped
                  ? t("notifications.markShownRead", { n: fmtNum(markCount, locale) })
                  : t("notifications.markAllRead")
              }
              locale={locale}
              back={view}
              disabled={markCount === 0}
              title={lri(
                scoped ? t("notifications.markShownHint") : t("notifications.markAllHint"),
              )}
            />
          </div>
        }
      />

      {/* A one-press control has no panel to reopen into, so a refusal is
          stated here. */}
      {error ? <Note tone="bad">{error}</Note> : null}

      <Card>
        <CardHead
          dense
          title={
            <span className="flex items-center gap-2">
              {t("notifications.title")}
              {unread ? (
                <span className="num rounded-pill bg-crit px-1.5 text-micro font-semibold leading-[18px] text-white">
                  {unread}
                </span>
              ) : null}
            </span>
          }
          trailing={
            <div className="flex flex-wrap items-center gap-1.5">
              <FilterChip href={href({ unread: unreadOnly ? null : "" })} active={unreadOnly}>
                {t("notifications.unread")}
              </FilterChip>
              <span aria-hidden className="mx-0.5 h-5 w-px bg-border" />
              {KINDS.map((k) => (
                <FilterChip
                  key={k}
                  href={href({ kind: toggleInList(kindFilter, k) })}
                  active={kindFilter.includes(k)}
                >
                  {t(`notifications.kinds.${k}`)}
                </FilterChip>
              ))}
            </div>
          }
        />

        {rows.length ? (
          <CardBody pad={false}>
            <ul className="flex flex-col">
              {rows.map((n) => {
                const Icon = KIND_ICON[n.kind];
                const tenant = n.tenantId ? tenants.find((x) => x.id === n.tenantId) : undefined;
                const body = (
                  <>
                    {/* Unread marker: a bar on the inline edge rather than a
                        tinted row. A whole-row tint on six of seven rows
                        reads as the table's own styling, not as state. */}
                    <span
                      aria-hidden
                      className={cn(
                        "absolute inset-y-0 start-0 w-[3px]",
                        n.read ? "bg-transparent" : "bg-accent",
                      )}
                    />
                    <Icon
                      className={cn(
                        "mt-0.5 size-[18px] shrink-0",
                        n.kind === "escalation" ? "text-crit" : "text-ink-3",
                      )}
                    />
                    <span className="flex min-w-0 flex-1 flex-col gap-1">
                      <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
                        <span
                          className={cn(
                            "min-w-0 text-ui leading-snug",
                            n.read ? "text-ink-2" : "font-medium text-ink",
                          )}
                        >
                          {locale === "ar" ? n.titleAr : n.title}
                        </span>
                        {n.severity ? (
                          <SeverityChip
                            severity={n.severity}
                            label={t(`severity.${n.severity}`)}
                            size="sm"
                          />
                        ) : null}
                        <Tag tone={KIND_TONE[n.kind]}>{t(`notifications.kinds.${n.kind}`)}</Tag>
                      </span>
                      <span className="text-body leading-relaxed text-ink-3">
                        {locale === "ar" ? n.bodyAr : n.body}
                      </span>
                      <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-meta text-muted">
                        {tenant ? (
                          <span className="flex items-center gap-1.5">
                            <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
                            {tenant.shortName}
                          </span>
                        ) : (
                          <span>{t("audit.platformScope")}</span>
                        )}
                        <span aria-hidden>·</span>
                        <span>{relative(n.at, t)}</span>
                        <span aria-hidden>·</span>
                        {/* The mirror check: email time, or an explicit
                            statement that no email was sent. */}
                        {n.emailedAt ? (
                          <span className="flex items-center gap-1">
                            <IconMail className="size-3 shrink-0" />
                            {t("notifications.emailedAt")}{" "}
                            <DateText>{fmtDateTime(n.emailedAt, locale)}</DateText>
                          </span>
                        ) : (
                          <span>{t("notifications.notEmailed")}</span>
                        )}
                      </span>
                    </span>
                  </>
                );

                return (
                  <li
                    key={n.id}
                    className="relative flex items-start border-b border-border-subtle last:border-0"
                  >
                    {/* The row stays a link rather than becoming a form that
                        marks read on the way through. Following a
                        notification is a navigation: it has to middle-click,
                        open in a new tab and be pasteable, and none of those
                        survive a POST. Marking read is therefore its own
                        press, beside it. */}
                    {n.href ? (
                      <Link
                        href={`/${locale}${n.href}`}
                        className="row-hover t-fast relative flex min-w-0 flex-1 gap-3 px-5 py-3.5 ps-6"
                      >
                        {body}
                      </Link>
                    ) : (
                      <div className="relative flex min-w-0 flex-1 gap-3 px-5 py-3.5 ps-6">
                        {body}
                      </div>
                    )}
                    {/* Only on unread rows. On a read one the control would
                        be present on every row and do nothing on any of
                        them, which is how a screen teaches people that its
                        buttons are decorative. */}
                    {n.read ? null : (
                      <span className="flex shrink-0 items-center self-stretch pe-4 ps-2">
                        <MarkReadButton
                          ids={[n.id]}
                          label={t("notifications.markRead")}
                          locale={locale}
                          back={view}
                          variant="quiet"
                        />
                      </span>
                    )}
                  </li>
                );
              })}
            </ul>
          </CardBody>
        ) : (
          <EmptyState
            title={t("notifications.allRead")}
            hint={t("notifications.allReadHint")}
            action={
              unreadOnly || kindFilter.length ? (
                <Link
                  href={base}
                  className="t-fast text-ui font-medium text-accent-text hover:underline"
                >
                  {t("common.clearAll")}
                </Link>
              ) : undefined
            }
          />
        )}
      </Card>

      <Note tone="neutral">{t("profile.notificationsHint")}</Note>
    </div>
  );
}
