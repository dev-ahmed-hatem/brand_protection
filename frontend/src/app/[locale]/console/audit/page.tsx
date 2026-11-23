import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { NotPermitted } from "@/components/chrome/guard";
import { can, integrityRun, listAuditEntries, listTenants } from "@/lib/data";
import {
  makeHref,
  paginate,
  readTableState,
  sortRows,
  toggleInList,
  type RawParams,
} from "@/lib/tableState";
import { DataTable, tableLabels, type Column } from "@/components/ui/DataTable";
import type { AuditEntry } from "@/lib/types";
import { fmtDate, fmtDateTime, fmtNum, lri } from "@/lib/format";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  CodeBlock,
  DataRow,
  DateText,
  FilterChip,
  Hash,
  Note,
  Num,
  SectionHead,
  StatTile,
  StatusPill,
  Tag,
  TenantMark,
} from "@/components/ui/primitives";
import { IconDownload, IconLock } from "@/components/chrome/icons";

/* Audit log (FR-ADM-12, FR-AUD-01…06).
 *
 * The screen has one job beyond listing records: making the integrity claim
 * checkable. A hash chain nobody verifies is a claim, not a control, so the
 * last verification run is the first thing on the page — with its record
 * count, its chain count, and its mismatch count — and the signed report is
 * downloadable from there.
 *
 * Three columns earn their width:
 *
 *   · Actor type. An agent proposal and a human acceptance of it are two
 *     records, and the distinction between a person, an agent and the
 *     system is the one FR-AUD-05 requires never be ambiguous.
 *   · Before and after. A configuration change without both is not an audit
 *     record, so a row with no value change says so rather than leaving two
 *     empty cells that look like missing data.
 *   · Chain position. Contiguous per tenant. A gap is the evidence of
 *     tampering the chain exists to produce.
 *
 * Note the deliberate recursion in the footer: exporting this log is itself
 * an audited data-access event.
 */

/* Tag tones, not StatusPill tones: an actor type is a label on a row,
 * not a health state. A person is the default reading, an agent is the one
 * worth catching the eye, and the system needs no emphasis at all. */
const ACTOR_TONE = { user: "accent", agent: "warn", system: "neutral" } as const;

const CATEGORIES = [
  "auth",
  "config",
  "case",
  "takedown",
  "escalation",
  "report",
  "data_access",
  "scan",
  "agent",
] as const;

const ACTOR_KINDS = ["user", "agent", "system"] as const;

export const instant = false;

export default async function AuditPage({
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

  /* The endpoints behind this screen each call `require('audit.view')` and
     refuse regardless of what is rendered — this only decides whether the
     viewer gets the screen or a sentence saying their role does not include
     it. Without it they would get a page of failed reads. */
  if (!(await can("audit.view"))) {
    return <NotPermitted capability="audit.view" locale={locale} t={t} />;
  }

  const ar = locale === "ar";
  const base = `/${locale}/console/audit`;

  const state = readTableState(sp, { defaultSort: "at", listKeys: ["cat", "actor", "tenant"] });
  const href = (patch: Record<string, string | number | null | undefined>) =>
    makeHref(base, sp, patch);

  const tenants = await listTenants();
  const integrity = await integrityRun();

  const all = await listAuditEntries({
    categories: state.lists.cat.length
      ? (state.lists.cat as Array<AuditEntry["category"]>)
      : undefined,
    actorKinds: state.lists.actor.length
      ? (state.lists.actor as Array<AuditEntry["actorKind"]>)
      : undefined,
    tenantId: state.lists.tenant[0],
    q: state.q,
  });

  const sorted = sortRows(all, state, {
    at: (e) => new Date(e.at).getTime(),
    actor: (e) => e.actor,
    category: (e) => e.category,
    action: (e) => e.action,
    object: (e) => e.objectId,
    chain: (e) => e.chainIndex,
  });
  const { rows, page, total } = paginate(sorted, state);

  const columns: Array<Column<AuditEntry>> = [
    {
      key: "at",
      label: t("caseDetail.when"),
      sortable: true,
      width: "148px",
      cell: (e) => (
        <DateText className="text-meta text-ink-2">{fmtDateTime(e.at, locale)}</DateText>
      ),
    },
    {
      key: "actor",
      label: t("audit.actor"),
      sortable: true,
      width: "178px",
      cell: (e) => (
        <span className="flex min-w-0 flex-col gap-0.5">
          <span className="truncate text-body font-medium text-ink">
            {ar ? e.actorAr : e.actor}
          </span>
          <span className="flex flex-wrap items-center gap-1.5">
            <Tag tone={ACTOR_TONE[e.actorKind]}>{t(`audit.actorKinds.${e.actorKind}`)}</Tag>
            {e.actorRole ? (
              <span className="truncate text-micro text-ink-3">{t(`roles.${e.actorRole}`)}</span>
            ) : null}
          </span>
        </span>
      ),
    },
    {
      key: "category",
      label: t("audit.category"),
      sortable: true,
      width: "132px",
      hideBelow: "lg",
      cell: (e) => (
        <span className="truncate text-body text-ink-2">{t(`audit.categories.${e.category}`)}</span>
      ),
    },
    {
      key: "action",
      label: t("caseDetail.action"),
      sortable: true,
      cell: (e) => (
        <span className="flex min-w-0 flex-col gap-1">
          <span className="text-body leading-snug text-ink">{ar ? e.actionAr : e.action}</span>
          {/* The timeout/human distinction. Only rendered where the record
              carries one, so its presence is itself information. */}
          {e.decision ? (
            <Tag tone={e.decision === "human_approved" ? "ok" : "warn"}>
              {t(`audit.decisions.${e.decision}`)}
            </Tag>
          ) : null}
        </span>
      ),
    },
    {
      key: "object",
      label: t("audit.object"),
      sortable: true,
      width: "168px",
      hideBelow: "md",
      cell: (e) => (
        <span className="flex min-w-0 flex-col gap-0.5">
          <span className="truncate text-micro uppercase tracking-wider text-ink-3">
            {e.objectType}
          </span>
          <span className="ident truncate text-meta text-ink-2">{e.objectId}</span>
        </span>
      ),
    },
    {
      key: "change",
      label: t("audit.change"),
      width: "230px",
      hideBelow: "lg",
      cell: (e) =>
        e.before === undefined && e.after === undefined ? (
          <span className="text-meta text-muted">{t("audit.noChange")}</span>
        ) : (
          <span className="flex min-w-0 flex-col gap-0.5">
            {e.before !== undefined ? (
              <span className="ident truncate text-meta text-crit-ink" title={lri(e.before)}>
                − {e.before}
              </span>
            ) : null}
            {e.after !== undefined ? (
              <span className="ident truncate text-meta text-ok-ink" title={lri(e.after)}>
                + {e.after}
              </span>
            ) : null}
          </span>
        ),
    },
    {
      key: "tenant",
      label: t("cases.tenant"),
      width: "124px",
      hideBelow: "md",
      cell: (e) => {
        if (!e.tenantId) {
          return <span className="text-meta text-muted">{t("audit.platformScope")}</span>;
        }
        const tenant = tenants.find((x) => x.id === e.tenantId)!;
        return (
          <span className="flex items-center gap-1.5">
            <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
            <span className="truncate text-body text-ink-2">{tenant.shortName}</span>
          </span>
        );
      },
    },
    {
      key: "chain",
      label: t("audit.chainPosition"),
      sortable: true,
      align: "end",
      width: "150px",
      hideBelow: "lg",
      cell: (e) => (
        <span className="flex flex-col items-end gap-0.5">
          <Num className="text-meta text-ink-2">#{fmtNum(e.chainIndex, locale)}</Num>
          <Hash sha={e.sha256} verified />
        </span>
      ),
    },
    {
      key: "req",
      label: t("audit.correlationId"),
      width: "148px",
      hideBelow: "lg",
      cell: (e) => (
        <span className="flex min-w-0 flex-col gap-0.5">
          <span className="ident truncate text-meta text-ink-2">{e.correlationId}</span>
          {e.ip ? <span className="ident truncate text-micro text-muted">{e.ip}</span> : null}
        </span>
      ),
    },
  ];

  return (
    <div className="flex flex-col gap-5">
      <SectionHead
        title={t("audit.title")}
        caption={t("audit.subtitle")}
        trailing={
          <Button size="sm" title={lri(t("audit.exportHint"))}>
            <IconDownload className="size-4" />
            {t("audit.exportLog")}
          </Button>
        }
      />

      {/* ── Integrity (FR-AUD-04/06) ──────────────────────────────────── */}
      {/* A deployment that has never run the sweep has nothing to report, and
          saying so beats rendering zeroes that read as a clean verification. */}
      {integrity ? (
      <Card>
        <CardHead
          title={t("audit.integrity")}
          dense
          trailing={
            <StatusPill
              tone={integrity.mismatches === 0 ? "ok" : "bad"}
              label={t("audit.integrityVerified")}
            />
          }
        />
        <CardBody className="grid grid-cols-1 gap-5 px-5 py-4 lg:grid-cols-[1fr_minmax(0,330px)]">
          <div className="flex flex-col gap-4">
            <div className="grid grid-cols-2 gap-x-6 gap-y-5 sm:grid-cols-4">
              <StatTile
                caption={t("audit.integrityRan")}
                value={fmtDate(integrity.ranAt, locale)}
                kind="date"
                tone="ok"
              />
              <StatTile
                caption={t("audit.recordHash")}
                value={fmtNum(integrity.auditRecords, locale)}
                hint={`${fmtNum(integrity.chains, locale)} ${ar ? "سلاسل" : "chains"}`}
              />
              <StatTile
                caption={t("caseDetail.evidence")}
                value={fmtNum(integrity.evidenceObjects, locale)}
              />
              <StatTile
                caption={ar ? "تعارضات" : "Mismatches"}
                value={fmtNum(integrity.mismatches, locale)}
                tone={integrity.mismatches === 0 ? "ok" : "crit"}
              />
            </div>
            <Note tone="accent">{t("audit.integrityHint")}</Note>
          </div>

          <div className="flex flex-col gap-3">
            <dl className="flex flex-col">
              <DataRow label={t("audit.integrityNext")}>
                <DateText>
                  {integrity.nextDueAt ? fmtDate(integrity.nextDueAt, locale) : "—"}
                </DateText>
              </DataRow>
              <DataRow label={t("audit.signedReport")}>
                <Hash sha={integrity.signedReportSha} verified />
              </DataRow>
            </dl>
            <Button size="sm" className="self-start">
              <IconDownload className="size-4" />
              {t("audit.downloadSigned")}
            </Button>
            <p className="flex items-start gap-1.5 text-meta leading-relaxed text-ink-3">
              <IconLock className="mt-0.5 size-3.5 shrink-0" />
              <span className="min-w-0">{t("audit.decisionHint")}</span>
            </p>
          </div>
        </CardBody>
      </Card>
      ) : (
        <Card>
          <CardHead title={t("audit.integrity")} dense />
          <CardBody className="px-5 py-4">
            <Note tone="accent">{t("audit.integrityHint")}</Note>
          </CardBody>
        </Card>
      )}

      {/* ── The log ──────────────────────────────────────────────────── */}
      <Card>
        <CardHead
          title={t("audit.title")}
          dense
          trailing={
            <div className="flex flex-col gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="label pe-1">{t("audit.actorKind")}</span>
                {ACTOR_KINDS.map((k) => (
                  <FilterChip
                    key={k}
                    href={href({ actor: toggleInList(state.lists.actor, k), page: null })}
                    active={state.lists.actor.includes(k)}
                  >
                    {t(`audit.actorKinds.${k}`)}
                  </FilterChip>
                ))}
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="label pe-1">{t("audit.category")}</span>
                {CATEGORIES.map((c) => (
                  <FilterChip
                    key={c}
                    href={href({ cat: toggleInList(state.lists.cat, c), page: null })}
                    active={state.lists.cat.includes(c)}
                  >
                    {t(`audit.categories.${c}`)}
                  </FilterChip>
                ))}
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="label pe-1">{t("cases.tenant")}</span>
                {tenants.map((x) => (
                  <FilterChip
                    key={x.id}
                    href={href({ tenant: toggleInList(state.lists.tenant, x.id), page: null })}
                    active={state.lists.tenant.includes(x.id)}
                  >
                    {x.shortName}
                  </FilterChip>
                ))}
              </div>
            </div>
          }
        />
        <DataTable
          rows={rows}
          columns={columns}
          state={state}
          page={page}
          total={total}
          href={href}
          labels={tableLabels(t)}
          rowKey={(e) => e.id}
          minWidth="1480px"
        />
      </Card>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <Card>
          <CardHead title={t("audit.change")} dense />
          <CardBody className="flex flex-col gap-3 px-5 py-4">
            <p className="text-body leading-relaxed text-ink-2">{t("audit.decisionHint")}</p>
            {/* A record as the API returns it. Shown because an integrator
                reading the audit feed needs the field names, and because it
                evidences that every FR-AUD-03 field is actually carried. */}
            <CodeBlock label={t("audit.recordHash")}>
              {`{
  "id": "au-10402",
  "at": "2026-11-20T22:40:00Z",
  "actor_kind": "user",
  "actor": "u-faisal",
  "actor_role": "approver",
  "tenant_id": "t-alnoor",
  "category": "escalation",
  "action": "escalation.decided",
  "object_type": "escalation",
  "object_id": "esc-329",
  "before": { "state": "awaiting_decision" },
  "after":  { "state": "approved", "action": "submit_takedown" },
  "decision": "human_approved",
  "correlation_id": "req_d5f8201c",
  "source_ip": "94.200.156.12",
  "chain_index": 48205,
  "sha256": "56304a41…4d2e8b"
}`}
            </CodeBlock>
          </CardBody>
        </Card>

        <div className="flex flex-col gap-4">
          <Note tone="warn">{t("audit.exportHint")}</Note>
          <Note tone="neutral">
            {ar
              ? "تَرفض جداول التدقيق أوامر التحديث والحذف على مستوى قاعدة البيانات، وتُطبَّق بمحفّزات وصلاحيات لا بعُرف تطبيقي. فحتى خطأ في الكود لا يمكنه تعديل سجل."
              : "Audit tables reject UPDATE and DELETE at the database level, enforced by triggers and privilege grants rather than by application convention — so a bug in application code cannot alter a record either."}
          </Note>
          <Note tone="good">
            {ar
              ? "تشارك سجلات كل عميل في سلسلة تجزئة خاصة به، فإزالة سجل أو تعديله قابل للكشف ولا يمكن إخفاؤه بإعادة كتابة الصفوف المجاورة."
              : "Each tenant's records participate in their own hash chain, so removing or altering a record is detectable and cannot be hidden by rewriting the neighbouring rows."}
          </Note>
        </div>
      </div>
    </div>
  );
}
