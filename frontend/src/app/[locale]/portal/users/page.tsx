import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { currentPortalUser, currentPrincipal, listUsers } from "@/lib/data";
import { fmtDate, fmtNum, lri, relative } from "@/lib/format";
import {
  Card,
  CardBody,
  CardHead,
  cn,
  DateText,
  Note,
  SectionHead,
  StatTile,
  StatusPill,
  Tag,
  TD,
  TH,
  TR,
  TableWrap,
  TenantMark,
} from "@/components/ui/primitives";
import { IconLock, IconPlus } from "@/components/chrome/icons";
import { ActionButton, ActionLink } from "@/components/domain/formShell";
import {
  InviteIssued,
  InviteUserPanel,
  SuspendPanel,
} from "@/components/domain/adminForms";
import { reactivateUserAction } from "@/lib/userActions";
import { errorMessage } from "@/lib/formResult";

/* Portal users, managed by the tenant themselves (FR-ADM-09, permission
 * matrix: client_admin manages own portal users).
 *
 * The list is hard-scoped to the session's tenant through `listUsers`, and
 * the note says so in the client's own terms — a client looking at a user
 * list on a shared platform is entitled to be told whose users they can see
 * and who can see theirs.
 *
 * MFA shows as a recommendation here, not a failure. A viewer without a
 * second factor is a risk worth naming but not an account we will block:
 * our policy must not be the reason a client cannot reach their own
 * evidence during an incident.
 */

const STATUS_TONE = { active: "ok", invited: "warn", suspended: "idle" } as const;

/* Per-viewer and per-tenant: this reads the session cookie, so it is never
   prerendered. Blocking rather than streamed, because a half-rendered
   security screen invites a decision from incomplete information. */
export const instant = false;

/** What a client administrator may grant. Narrower than the console's
 *  list, and narrower than the payload could ask for: the endpoint forces a
 *  client_admin's invitation to a client role in their own tenant whatever
 *  arrives, so this is a convenience rather than the control. */
const CLIENT_ROLES = ["client_admin", "client_viewer"] as const;

export default async function PortalUsersPage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  /* Which panel is open, on whom, the refusal from the last attempt, and
     the invitation link when one has just been issued. */
  searchParams: Promise<{
    act?: string;
    id?: string;
    invited?: string;
    token?: string;
    error?: string;
    m?: string;
    mAr?: string;
  }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);
  const query = await searchParams;

  const me = await currentPortalUser();
  const tenant = (await currentPrincipal()).tenant;
  if (!tenant) notFound();
  /* Scoped to this tenant. There is no route parameter and no filter a
     portal user could change to widen it (FR-POR-07). */
  /* Scoped by the server to the session's tenant whatever is passed, so a
     client administrator sees only their own portal users (FR-ADM-09). */
  const users = await listUsers({ scope: "tenant", tenantId: tenant.id });

  const isAdmin = me.role === "client_admin";
  const noMfa = users.filter((u) => !u.mfaEnrolled).length;

  const back = `/${locale}/portal/users`;
  const panel = query.act ?? "";
  const subject = query.id ?? "";
  const error = errorMessage(locale, query, t("actions.failed"));

  return (
    <div className="flex flex-col gap-5">
      <SectionHead
        title={t("portal.usersTitle")}
        caption={t("portal.usersSubtitle")}
        trailing={
          <ActionLink href={`${back}?act=invite`} variant="primary">
            <IconPlus className="size-4" />
            {t("portal.inviteUser")}
          </ActionLink>
        }
      />

      {/* Above everything else and never folded away: when the email did not
          go out, the invitation link exists only here. */}
      {query.invited ? (
        <InviteIssued
          email={query.invited}
          token={query.token}
          locale={locale}
          t={t}
        />
      ) : null}
      {error && !panel ? <Note tone="bad">{error}</Note> : null}

      {panel === "invite" ? (
        <InviteUserPanel
          roles={CLIENT_ROLES}
          scope="tenant"
          tenantId={tenant.id}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}
      {panel === "suspend" && subject ? (
        <SuspendPanel
          userId={subject}
          name={users.find((u) => u.id === subject)?.name ?? ""}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}

      <Card>
        <CardBody className="grid grid-cols-2 gap-x-6 gap-y-6 px-5 py-5 sm:grid-cols-3 sm:gap-x-8">
          <StatTile
            caption={t("portal.usersTitle")}
            value={fmtNum(users.filter((u) => u.status === "active").length, locale)}
            hint={`${fmtNum(users.filter((u) => u.status === "invited").length, locale)} ${t("users.statuses.invited").toLowerCase()}`}
          />
          <StatTile
            caption={t("roles.client_admin")}
            value={fmtNum(users.filter((u) => u.role === "client_admin").length, locale)}
          />
          <StatTile
            caption={t("users.mfaNone")}
            value={fmtNum(noMfa, locale)}
            hint={noMfa ? t("common.recommended") : undefined}
            tone={noMfa ? "crit" : "ok"}
          />
        </CardBody>
      </Card>

      <Card>
        <CardHead
          dense
          title={
            <span className="flex min-w-0 items-center gap-2">
              <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
              <span className="min-w-0 truncate">
                {locale === "ar" ? tenant.nameAr : tenant.name}
              </span>
            </span>
          }
        />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap minWidth="860px">
            <thead>
              <tr>
                <TH>{t("users.user")}</TH>
                <TH width="190px">{t("users.role")}</TH>
                <TH width="180px">{t("users.mfa")}</TH>
                <TH width="160px" className="hidden md:table-cell">
                  {t("users.lastSignIn")}
                </TH>
                <TH width="126px">{t("common.status")}</TH>
                <TH width="118px" align="end" srLabel={t("common.actions")} />
              </tr>
            </thead>
            <tbody>
              {users.map((u) => {
                const isSelf = u.id === me.id;
                return (
                  <TR key={u.id}>
                    <TD>
                      <span className="flex items-center gap-2.5">
                        <span
                          aria-hidden
                          className={cn(
                            "inline-flex size-8 shrink-0 items-center justify-center rounded-pill font-mono text-meta font-semibold",
                            u.status === "suspended"
                              ? "bg-inset text-muted"
                              : "bg-accent-subtle text-accent-text",
                          )}
                        >
                          {u.initials}
                        </span>
                        <span className="flex min-w-0 flex-col">
                          <span className="flex min-w-0 flex-wrap items-center gap-1.5">
                            <span className="min-w-0 truncate text-ui font-medium text-ink">
                              {locale === "ar" ? u.nameAr : u.name}
                            </span>
                            {isSelf ? <Tag tone="accent">{t("common.account")}</Tag> : null}
                          </span>
                          <span className="ident truncate text-meta text-ink-3">{u.email}</span>
                        </span>
                      </span>
                    </TD>
                    <TD>
                      <span className="text-body text-ink-2">{t(`roles.${u.role}`)}</span>
                    </TD>
                    <TD>
                      {u.mfaEnrolled && u.mfaMethod ? (
                        <span className="flex items-center gap-1.5 text-body text-ink-2">
                          <IconLock className="size-3.5 shrink-0 text-ink-3" />
                          {t(`users.mfaMethods.${u.mfaMethod}`)}
                        </span>
                      ) : (
                        <StatusPill tone="warn" label={t("common.recommended")} />
                      )}
                    </TD>
                    <TD className="hidden md:table-cell">
                      <span className="flex min-w-0 flex-col gap-0.5">
                        <span className="text-body text-ink-2">
                          {u.lastSignInAt ? relative(u.lastSignInAt, t) : t("users.neverSignedIn")}
                        </span>
                        <DateText className="text-meta text-ink-3">
                          {fmtDate(u.createdAt, locale)}
                        </DateText>
                      </span>
                    </TD>
                    <TD>
                      <StatusPill
                        tone={STATUS_TONE[u.status]}
                        label={t(`users.statuses.${u.status}`)}
                      />
                    </TD>
                    <TD align="end">
                      {/* A client_admin cannot suspend themselves, and a
                          viewer cannot manage anyone. */}
                      {!isAdmin ? (
                        <span className="text-meta text-ink-3">{t("users.viewerOnly")}</span>
                      ) : u.status === "invited" ? (
                        <ActionLink href={`${back}?act=invite&id=${u.id}`}>
                          {t("users.resendInvite")}
                        </ActionLink>
                      ) : u.status === "suspended" ? (
                        <ActionButton
                          action={reactivateUserAction}
                          fields={{ userId: u.id }}
                          locale={locale}
                          back={back}
                          label={t("users.reactivate")}
                          variant="quiet"
                        />
                      ) : isSelf ? (
                        /* A short marker with the sentence on hover: the
                           full explanation wraps to four lines in a column
                           this narrow and pushes every other row apart. */
                        <span
                          className="inline-flex h-7 items-center whitespace-nowrap px-1 text-meta text-ink-3"
                          title={lri(t("users.notYourself"))}
                        >
                          {t("common.account")}
                        </span>
                      ) : (
                        <ActionLink href={`${back}?act=suspend&id=${u.id}`} variant="danger">
                          {t("users.suspend")}
                        </ActionLink>
                      )}
                    </TD>
                  </TR>
                );
              })}
            </tbody>
          </TableWrap>
        </CardBody>
        <CardBody className="flex flex-col gap-3 border-t border-border-subtle px-5 py-4">
          <Note tone="neutral">{t("portal.rolesHint")}</Note>
          <Note tone="good">{t("portal.onlyYourOrg")}</Note>
        </CardBody>
      </Card>
    </div>
  );
}
