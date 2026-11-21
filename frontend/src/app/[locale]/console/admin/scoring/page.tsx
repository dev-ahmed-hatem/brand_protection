import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { SCORING_RULES, SEVERITY_BANDS } from "@/lib/mock/ops";
import { fmtNum, sevHex } from "@/lib/format";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  Input,
  Meter,
  Note,
  SectionHead,
  SeverityChip,
  TD,
  TH,
  TableWrap,
  Toggle,
  cn,
} from "@/components/ui/primitives";

/* Scoring rule editor.
 *
 * The claim: severity is set by a weighted rule engine whose rules and
 * weights are *data*, editable here with change audit and no deployment —
 * and no model output ever sets a severity. Mandatory rules carry a
 * severity floor and cannot be disabled, which is why their toggle is
 * fixed on and their floor is shown explicitly. */

export default async function ScoringPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  const maxWeight = Math.max(...SCORING_RULES.map((r) => r.weight));

  return (
    <div className="flex flex-col gap-5">
      <SectionHead
        title={t("scoring.title")}
        caption={t("scoring.subtitle")}
        trailing={
          <Button variant="primary" size="sm">
            {t("common.save")}
          </Button>
        }
      />

      <Note tone="accent">{t("caseDetail.scoreExplain")}</Note>

      {/* Severity bands. The mapping from score to severity is itself
          configuration, so it is shown as a band table rather than implied. */}
      <Card>
        <CardHead title={t("scoring.bands")} dense />
        <CardBody className="px-5 py-4">
          <ul className="flex flex-col gap-2.5">
            {SEVERITY_BANDS.map((b) => (
              <li key={b.severity} className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
                <span className="basis-[112px]">
                  <SeverityChip severity={b.severity} label={t(`severity.${b.severity}`)} size="sm" />
                </span>
                <span className="num shrink-0 basis-[96px] text-[12.5px] text-ink-2">
                  {fmtNum(b.from, locale)}–{fmtNum(b.to, locale)}
                </span>
                {/* Band extent drawn against the full 0–130 scale so the
                    relative width of each band is legible at a glance. */}
                <span className="relative block h-3 min-w-0 grow overflow-hidden rounded-[2px] bg-surface-2">
                  <span
                    className="absolute inset-y-0 rounded-[2px]"
                    style={{
                      insetInlineStart: `${(b.from / 130) * 100}%`,
                      inlineSize: `${((b.to - b.from) / 130) * 100}%`,
                      backgroundColor: sevHex[b.severity],
                    }}
                  />
                </span>
              </li>
            ))}
          </ul>
        </CardBody>
      </Card>

      <Card>
        <CardHead
          title={t("scoring.rule")}
          caption={`${SCORING_RULES.length} ${t("common.results")}`}
          dense
        />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap>
            <thead>
              <tr>
                <TH>{t("scoring.rule")}</TH>
                <TH width="196px">{t("caseDetail.weight")}</TH>
                <TH width="128px">{t("scoring.floor")}</TH>
                <TH width="96px" align="center">
                  {t("scoring.enabled")}
                </TH>
              </tr>
            </thead>
            <tbody>
              {SCORING_RULES.map((r) => (
                <tr
                  key={r.id}
                  className={cn("transition-colors hover:bg-surface-2", !r.enabled && "opacity-55")}
                >
                  <TD>
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="text-[12.5px] font-medium text-ink">
                        {locale === "ar" ? r.labelAr : r.label}
                      </span>
                      {r.mandatory ? (
                        <span
                          className="rounded-[2px] border border-crit/35 bg-crit-soft px-1 py-px text-[9.5px] font-bold uppercase tracking-wider text-crit-ink"
                          title={t("scoring.mandatoryHint")}
                        >
                          {t("scoring.mandatory")}
                        </span>
                      ) : null}
                    </span>
                    <span className="mt-0.5 flex flex-wrap gap-1">
                      {r.appliesTo.map((a) => (
                        <span
                          key={a}
                          className="rounded-[2px] bg-surface-2 px-1 py-px text-[10px] text-ink-3"
                        >
                          {t(`abuse.${a}`)}
                        </span>
                      ))}
                    </span>
                  </TD>
                  <TD>
                    <span className="flex items-center gap-2">
                      <Input value={String(r.weight)} mono className="w-14 shrink-0 text-center" />
                      <Meter
                        value={r.weight}
                        max={maxWeight}
                        tone={r.mandatory ? "crit" : "ink"}
                        className="min-w-0 grow"
                      />
                    </span>
                  </TD>
                  <TD>
                    {r.floor ? (
                      <SeverityChip severity={r.floor} label={t(`severity.${r.floor}`)} size="sm" />
                    ) : (
                      <span className="text-[12px] text-muted">—</span>
                    )}
                  </TD>
                  <TD align="center">
                    <Toggle on={r.enabled} label={t("scoring.enabled")} />
                  </TD>
                </tr>
              ))}
            </tbody>
          </TableWrap>
        </CardBody>
      </Card>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Note tone="warn">{t("scoring.mandatoryHint")}</Note>
        <Note tone="neutral">
          {locale === "ar"
            ? "يمكن لمحلّل أو مُعتمِد تجاوز الخطورة يدوياً، ويُسجّل التجاوز الفاعل والقيمة السابقة والجديدة وسبباً إلزامياً."
            : "An analyst or approver may override a severity manually; the override records the actor, the previous and new values, and a mandatory reason."}
        </Note>
      </div>
    </div>
  );
}
