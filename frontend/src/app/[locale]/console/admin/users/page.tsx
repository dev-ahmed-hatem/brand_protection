import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { NotPermitted } from "@/components/chrome/guard";
import { can, currentUser, listTenants, listUsers } from "@/lib/data";
import { makeHref, toggleInList, type RawParams } from "@/lib/tableState";
import { ActionButton, ActionLink } from "@/components/domain/formShell";
import {
  InviteIssued,
  InviteUserPanel,
  RolePanel,
  SuspendPanel,
} from "@/components/domain/adminForms";
import { reactivateUserAction } from "@/lib/userActions";
import { errorMessage } from "@/lib/formResult";
import type { Locale } from "@/i18n";
import { fmtDate, fmtNum, lri, relative } from "@/lib/format";
import type { PlatformUser, Role } from "@/lib/types";
import {
  Card,
  CardBody,
  CardHead,
  Chevron,
  cn,
  FilterChip,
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
import { IconKey, IconLock, IconPlus } from "@/components/chrome/icons";

/* Users and roles (FR-ADM-09, FR-RBAC-01/02).
 *
 * Operator staff and tenant portal users are one list type split into two
 * tables, because the columns that matter differ: a tenant user has a
 * tenant and no cross-tenant capability, and an operator user has a role
 * that decides what they may do to every tenant.
 *
 * Two states are left visible rather than tidied away:
 *
 *   · An invited operator with no second factor. MFA is enforced at first
 *     sign-in, so this row is what "mandatory" looks like in the data —
 *     not a warning banner asking them to enrol.
 *   · A suspended analyst. Suspension invalidates sessions immediately and
 *     retains the audit history, so the row stays with its last sign-in
 *     intact instead of disappearing.
 *
 * The permission matrix at the foot is the specification's table rendered
 * from the role unions, so it cannot drift from the types. It is reference,
 * not control: every authorisation decision is made server-side against the
 * authenticated principal, and hiding a button has never been the control
 * (FR-RBAC-02).
 */

const STATUS_TONE = { active: "ok", invited: "warn", suspended: "idle" } as const;

const OPERATOR_ROLES: Role[] = ["super_admin", "operator_admin", "analyst", "approver"];
const TENANT_ROLES: Role[] = ["client_admin", "client_viewer"];

/** The permission matrix, keyed to the i18n `users.caps.*` strings.
 *  `true` grants, `false` is an explicit refusal worth seeing (an analyst
 *  cannot approve), `"own"` grants within the user's own tenant only, and
 *  `null` renders as not applicable. */
type Grant = true | false | "own" | null;

const MATRIX: Array<{ cap: string; grants: Record<Role, Grant> }> = [
  {
    cap: "tenantCrud",
    grants: { super_admin: true, operator_admin: true, analyst: null, approver: null, client_admin: null, client_viewer: null },
  },
  {
    cap: "quotaOverride",
    grants: { super_admin: true, operator_admin: true, analyst: null, approver: null, client_admin: null, client_viewer: null },
  },
  {
    cap: "configureAssets",
    grants: { super_admin: true, operator_admin: true, analyst: null, approver: null, client_admin: null, client_viewer: null },
  },
  {
    cap: "configureEscalation",
    grants: { super_admin: true, operator_admin: true, analyst: null, approver: null, client_admin: null, client_viewer: null },
  },
  {
    cap: "editTemplate",
    grants: { super_admin: true, operator_admin: true, analyst: null, approver: null, client_admin: null, client_viewer: null },
  },
  {
    cap: "viewAll",
    grants: { super_admin: true, operator_admin: true, analyst: true, approver: true, client_admin: null, client_viewer: null },
  },
  {
    cap: "viewOwn",
    grants: { super_admin: true, operator_admin: true, analyst: true, approver: true, client_admin: "own", client_viewer: "own" },
  },
  {
    cap: "triage",
    grants: { super_admin: true, operator_admin: null, analyst: true, approver: true, client_admin: null, client_viewer: null },
  },
  {
    cap: "falsePositive",
    grants: { super_admin: true, operator_admin: null, analyst: true, approver: true, client_admin: null, client_viewer: null },
  },
  {
    cap: "draftTakedown",
    grants: { super_admin: true, operator_admin: null, analyst: true, approver: true, client_admin: null, client_viewer: null },
  },
  {
    /* The refusal that matters. An analyst drafts and can never approve. */
    cap: "approveTakedown",
    grants: { super_admin: true, operator_admin: null, analyst: false, approver: true, client_admin: null, client_viewer: null },
  },
  {
    cap: "decideEscalation",
    grants: { super_admin: true, operator_admin: null, analyst: false, approver: true, client_admin: null, client_viewer: null },
  },
  {
    cap: "generateReport",
    grants: { super_admin: true, operator_admin: true, analyst: true, approver: true, client_admin: null, client_viewer: null },
  },
  {
    cap: "publishReport",
    grants: { super_admin: true, operator_admin: true, analyst: null, approver: null, client_admin: null, client_viewer: null },
  },
  {
    cap: "confirmRemediation",
    grants: { super_admin: true, operator_admin: true, analyst: true, approver: true, client_admin: true, client_viewer: null },
  },
  {
    cap: "exportData",
    grants: { super_admin: true, operator_admin: true, analyst: true, approver: true, client_admin: "own", client_viewer: null },
  },
  {
    cap: "viewAudit",
    grants: { super_admin: true, operator_admin: "own", analyst: null, approver: null, client_admin: "own", client_viewer: null },
  },
  {
    cap: "manageUsers",
    grants: { super_admin: true, operator_admin: "own", analyst: null, approver: null, client_admin: "own", client_viewer: null },
  },
];

const ALL_ROLES: Role[] = [...OPERATOR_ROLES, ...TENANT_ROLES];

/** One matrix cell. The three outcomes are visually distinct because they
 *  mean different things, and each carries its own text alternative — a
 *  table of 108 bare ticks and dashes is unreadable to a screen reader
 *  otherwise.
 *
 *  Every wrapper is `relative`, and that is load-bearing rather than tidy.
 *  `.sr-only` is `position: absolute`, so without a positioned ancestor its
 *  containing block is the initial one — the spans then sit at their static
 *  x inside a 1120px-wide table, escape the scroll container that is
 *  supposed to clip them, and stretch the DOCUMENT's scroll width to 1083px
 *  on a 390px screen. The table scrolled correctly and the page scrolled
 *  sideways behind it, which is the one thing the layout rules forbid. */
function GrantCell({
  grant,
  labels,
}: {
  grant: Grant;
  labels: { granted: string; refused: string; own: string; na: string };
}) {
  if (grant === true) {
    return (
      <span className="relative flex justify-center text-ok-ink" title={labels.granted}>
        <svg viewBox="0 0 16 16" aria-hidden className="size-3.5" fill="none">
          <path
            d="M3 8.5l3.2 3.2L13 5"
            stroke="currentColor"
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
        <span className="sr-only">{labels.granted}</span>
      </span>
    );
  }
  if (grant === false) {
    /* Not the same mark as "not applicable". An explicit refusal is the
       whole point of four-eyes and must never read as an absence. */
    return (
      <span className="relative flex justify-center text-crit-ink" title={labels.refused}>
        <svg viewBox="0 0 16 16" aria-hidden className="size-3.5" fill="none">
          <path
            d="M4 4l8 8M12 4l-8 8"
            stroke="currentColor"
            strokeWidth="2.2"
            strokeLinecap="round"
          />
        </svg>
        <span className="sr-only">{labels.refused}</span>
      </span>
    );
  }
  if (grant === "own") {
    return (
      <span className="flex justify-center">
        <Tag tone="accent">{labels.own}</Tag>
      </span>
    );
  }
  return (
    <span className="relative flex justify-center text-border-strong">
      <span aria-hidden>—</span>
      <span className="sr-only">{labels.na}</span>
    </span>
  );
}

function UserRow({
  u,
  locale,
  t,
  tenantName,
  tenantMark,
  tenantAccent,
  isSelf,
  back,
}: {
  u: PlatformUser;
  locale: Locale;
  t: (k: string) => string;
  tenantName?: string;
  tenantMark?: string;
  tenantAccent?: string;
  isSelf: boolean;
  back: string;
}) {
  return (
    <TR>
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
              <span
                className={cn(
                  "min-w-0 truncate text-ui",
                  u.status === "suspended" ? "text-muted" : "font-medium text-ink",
                )}
              >
                {locale === "ar" ? u.nameAr : u.name}
              </span>
              {isSelf ? <Tag tone="accent">{t("common.account")}</Tag> : null}
            </span>
            <span className="ident truncate text-meta text-ink-3">{u.email}</span>
          </span>
        </span>
      </TD>

      {tenantName ? (
        <TD>
          <span className="flex items-center gap-1.5">
            <TenantMark mark={tenantMark!} accent={tenantAccent!} size="sm" />
            <span className="truncate text-body text-ink-2">{tenantName}</span>
          </span>
        </TD>
      ) : null}

      <TD>
        <span className="truncate text-body text-ink-2">{t(`roles.${u.role}`)}</span>
      </TD>

      <TD>
        {/* An operator with no factor is not merely "not enrolled" — they
            cannot sign in at all, so the tone differs by scope. */}
        {u.mfaEnrolled && u.mfaMethod ? (
          <span className="flex items-center gap-1.5 text-body text-ink-2">
            {u.mfaMethod === "webauthn" ? (
              <IconKey className="size-3.5 shrink-0 text-ink-3" />
            ) : (
              <IconLock className="size-3.5 shrink-0 text-ink-3" />
            )}
            {t(`users.mfaMethods.${u.mfaMethod}`)}
          </span>
        ) : (
          <StatusPill
            tone={u.scope === "operator" ? "bad" : "warn"}
            label={t("users.mfaNone")}
          />
        )}
      </TD>

      <TD className="hidden md:table-cell">
        <span className="flex min-w-0 flex-col gap-0.5">
          <span className="text-body text-ink-2">
            {u.lastSignInAt ? relative(u.lastSignInAt, t) : t("users.neverSignedIn")}
          </span>
          <span className="text-meta text-ink-3">
            {t("common.created")} {fmtDate(u.createdAt, locale)}
          </span>
        </span>
      </TD>

      <TD>
        <StatusPill tone={STATUS_TONE[u.status]} label={t(`users.statuses.${u.status}`)} />
      </TD>

      <TD align="end">
        <span className="flex flex-wrap justify-end gap-1">
          {u.status === "invited" ? (
            /* Reissuing is the invite form again, prefilled: the endpoint
               replaces the outstanding token rather than refusing a second
               invitation, so there is nothing separate to call. */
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
          ) : (
            <>
              {/* You cannot change your own role, and you cannot suspend
                  yourself. Both are refused by the server; the disabled
                  control says so before the press rather than after. */}
              <ActionLink href={`${back}?act=role&id=${u.id}`}>
                {t("users.changeRole")}
              </ActionLink>
              {isSelf ? (
                <span
                  className="inline-flex h-7 items-center px-1 text-meta text-ink-3"
                  title={lri(t("users.notYourself"))}
                >
                  {t("common.account")}
                </span>
              ) : (
                <ActionLink href={`${back}?act=suspend&id=${u.id}`} variant="danger">
                  {t("users.suspend")}
                </ActionLink>
              )}
            </>
          )}
        </span>
      </TD>
    </TR>
  );
}

export const instant = false;

export default async function UsersPage({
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

  /* The endpoints behind this screen each call `require('users.manage')` and
     refuse regardless of what is rendered — this only decides whether the
     viewer gets the screen or a sentence saying their role does not include
     it. Without it they would get a page of failed reads. */
  if (!(await can("users.manage"))) {
    return <NotPermitted capability="users.manage" locale={locale} t={t} />;
  }

  const base = `/${locale}/console/admin/users`;
  const panel = typeof sp.act === "string" ? sp.act : "";
  const subject = typeof sp.id === "string" ? sp.id : "";
  const asText = (key: string) =>
    typeof sp[key] === "string" ? (sp[key] as string) : undefined;
  const error = errorMessage(locale, {
    error: asText("error"),
    m: asText("m"),
    mAr: asText("mAr"),
  }, t("actions.failed"));
  /* The filters live in the query too, so the panel returns to the view it
     was opened from rather than to an unfiltered first page. */
  const back = makeHref(base, sp, { act: null, id: null, error: null, m: null, mAr: null, invited: null, token: null });
  const href = (patch: Record<string, string | number | null | undefined>) =>
    makeHref(base, sp, patch);

  const statusFilter =
    (Array.isArray(sp.st) ? sp.st[0] : sp.st)?.split(",").filter(Boolean) ?? [];

  const me = await currentUser();
  const tenants = await listTenants();

  const narrow = (rows: PlatformUser[]) =>
    statusFilter.length ? rows.filter((u) => statusFilter.includes(u.status)) : rows;

  const grantLabels = {
    granted: t("users.granted"),
    refused: t("users.refused"),
    own: t("users.ownTenantOnly"),
    na: t("users.notApplicable"),
  };

  const operators = narrow(await listUsers({ scope: "operator" }));
  const tenantUsers = narrow(await listUsers({ scope: "tenant" }));
  const all = await listUsers();

  return (
    <div className="flex flex-col gap-5">
      <nav className="flex items-center gap-1.5 text-body text-ink-3">
        <Link href={`/${locale}/console/admin`} className="hover:text-ink hover:underline">
          {t("admin.tenantsTitle")}
        </Link>
        <Chevron size={11} />
        <span className="text-ink-2">{t("users.title")}</span>
      </nav>

      <SectionHead
        title={t("users.title")}
        caption={t("users.subtitle")}
        trailing={
          <ActionLink href={`${base}?act=invite`} variant="primary">
            <IconPlus className="size-4" />
            {t("users.inviteUser")}
          </ActionLink>
        }
      />

      {/* Said before anything else on the page and never folded away: when
          the email did not go out, the link exists only here. */}
      {asText("invited") ? (
        <InviteIssued
          email={asText("invited")!}
          token={asText("token") ?? undefined}
          locale={locale}
          t={t}
        />
      ) : null}
      {error && !panel ? <Note tone="bad">{error}</Note> : null}

      {panel === "invite" ? (
        <InviteUserPanel
          roles={ALL_ROLES}
          tenants={tenants}
          scope="operator"
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}
      {panel === "role" && subject ? (
        <RolePanel
          userId={subject}
          current={all.find((u) => u.id === subject)?.role ?? "analyst"}
          roles={ALL_ROLES}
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
          name={all.find((u) => u.id === subject)?.name ?? ""}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}

      <Card>
        <CardBody className="grid grid-cols-2 gap-x-6 gap-y-6 px-5 py-5 sm:grid-cols-4 sm:gap-x-8">
          <StatTile
            caption={t("users.operatorStaff")}
            value={fmtNum((await listUsers({ scope: "operator" })).length, locale)}
          />
          <StatTile
            caption={t("users.tenantUsers")}
            value={fmtNum((await listUsers({ scope: "tenant" })).length, locale)}
          />
          <StatTile
            caption={t("users.statuses.invited")}
            value={fmtNum(all.filter((u) => u.status === "invited").length, locale)}
            tone="accent"
          />
          <StatTile
            caption={t("users.mfaNone")}
            value={fmtNum(all.filter((u) => !u.mfaEnrolled).length, locale)}
            hint={t("settings.mfaTenantHint").split(",")[0]}
            tone="crit"
          />
        </CardBody>
      </Card>

      {/* ── Operator staff ──────────────────────────────────────────── */}
      <Card>
        <CardHead
          title={t("users.operatorStaff")}
          dense
          trailing={
            <div className="flex flex-wrap items-center gap-1.5">
              {(["active", "invited", "suspended"] as const).map((st) => (
                <FilterChip
                  key={st}
                  href={href({ st: toggleInList(statusFilter, st) })}
                  active={statusFilter.includes(st)}
                >
                  {t(`users.statuses.${st}`)}
                </FilterChip>
              ))}
            </div>
          }
        />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap minWidth="1000px">
            <thead>
              <tr>
                <TH>{t("users.user")}</TH>
                <TH width="190px">{t("users.role")}</TH>
                <TH width="188px">{t("users.mfa")}</TH>
                <TH width="160px" className="hidden md:table-cell">
                  {t("users.lastSignIn")}
                </TH>
                <TH width="128px">{t("common.status")}</TH>
                <TH width="128px" align="end" srLabel={t("common.actions")} />
              </tr>
            </thead>
            <tbody>
              {operators.map((u) => (
                <UserRow
                  key={u.id}
                  u={u}
                  locale={locale}
                  t={t}
                  isSelf={u.id === me.id}
                  back={back}
                />
              ))}
            </tbody>
          </TableWrap>
        </CardBody>
        <CardBody className="flex flex-col gap-3 border-t border-border-subtle px-5 py-4">
          <Note tone="warn">{t("users.invitedHint")}</Note>
          <Note tone="neutral">{t("users.suspendedHint")}</Note>
        </CardBody>
      </Card>

      {/* ── Tenant portal users ─────────────────────────────────────── */}
      <Card>
        <CardHead title={t("users.tenantUsers")} dense />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap minWidth="1120px">
            <thead>
              <tr>
                <TH>{t("users.user")}</TH>
                <TH width="150px">{t("cases.tenant")}</TH>
                <TH width="180px">{t("users.role")}</TH>
                <TH width="188px">{t("users.mfa")}</TH>
                <TH width="160px" className="hidden md:table-cell">
                  {t("users.lastSignIn")}
                </TH>
                <TH width="128px">{t("common.status")}</TH>
                <TH width="128px" align="end" srLabel={t("common.actions")} />
              </tr>
            </thead>
            <tbody>
              {tenantUsers.map((u) => {
                const tenant = tenants.find((x) => x.id === u.tenantId)!;
                return (
                  <UserRow
                    key={u.id}
                    u={u}
                    locale={locale}
                    t={t}
                    tenantName={tenant.shortName}
                    tenantMark={tenant.mark}
                    tenantAccent={tenant.accent}
                    isSelf={false}
                    back={back}
                  />
                );
              })}
            </tbody>
          </TableWrap>
        </CardBody>
      </Card>

      {/* ── Permission matrix ───────────────────────────────────────── */}
      <Card>
        <CardHead
          title={t("users.permissionMatrix")}
          caption={t("users.permissionMatrixHint")}
          dense
        />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap minWidth="1120px">
            <thead>
              <tr>
                <TH>{t("users.capability")}</TH>
                {ALL_ROLES.map((r) => (
                  <TH key={r} width="124px" align="center">
                    {t(`roles.${r}`)}
                  </TH>
                ))}
              </tr>
            </thead>
            <tbody>
              {MATRIX.map((row) => (
                <TR key={row.cap}>
                  <TD>
                    <span className="text-body text-ink">{t(`users.caps.${row.cap}`)}</span>
                  </TD>
                  {ALL_ROLES.map((r) => (
                    <TD key={r} align="center">
                      <GrantCell grant={row.grants[r]} labels={grantLabels} />
                    </TD>
                  ))}
                </TR>
              ))}
            </tbody>
          </TableWrap>
        </CardBody>
        <CardBody className="flex flex-col gap-3 border-t border-border-subtle px-5 py-4">
          <Note tone="accent">{t("users.fourEyesNote")}</Note>
          <p className="text-meta leading-relaxed text-ink-3" title={lri("FR-RBAC-03")}>
            {locale === "ar"
              ? "تُنفَّذ الوكلاء بهوية خدمة مخصّصة مقصورة على عميل واحد لمدة مهمة واحدة. ولا يمكن لوكيل أن يقرأ عبر العملاء."
              : "Agents execute with a dedicated service principal scoped to a single tenant for the duration of one task. An agent can never read across tenants."}
          </p>
        </CardBody>
      </Card>
    </div>
  );
}
