import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { currentPortalUser, currentPrincipal, listUsers } from "@/lib/data";
import { fmtDate, fmtNum, relative } from "@/lib/format";
import {
  Button,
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

export default async function PortalUsersPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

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

  return (
    <div className="flex flex-col gap-5">
      <SectionHead
        title={t("portal.usersTitle")}
        caption={t("portal.usersSubtitle")}
        trailing={
          <Button variant="primary" size="sm" disabled={!isAdmin}>
            <IconPlus className="size-4" />
            {t("portal.inviteUser")}
          </Button>
        }
      />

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
                <TH width="118px" align="end" />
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
                      {u.status === "invited" ? (
                        <Button size="sm" variant="quiet" disabled={!isAdmin}>
                          {t("users.resendInvite")}
                        </Button>
                      ) : (
                        <Button size="sm" variant="quiet" disabled={!isAdmin || isSelf}>
                          {t("users.suspend")}
                        </Button>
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
